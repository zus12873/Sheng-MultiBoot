// Optional Playwright integration test. Runs an isolated copy with no adb calls.
const assert = require("node:assert/strict");
const {test} = require("node:test");
const {spawn,execFileSync} = require("node:child_process");
const {once} = require("node:events");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const {chromium} = require("playwright");

const output = process.env.SHENG_SCREENSHOTS;
const source = path.join(__dirname,"..");

async function launch(root) {
    const proc = spawn(process.env.PYTHON || "python3", ["-B","start.py","--no-open"], {
        cwd:root, stdio:["ignore","pipe","pipe"],
    });
    const errorLog = [];
    proc.stderr.on("data", data=>errorLog.push(data.toString()));
    try {
        const url = await new Promise((resolve,reject)=>{
            const timer = setTimeout(()=>reject(Error("No loopback server")),12000);
            let combined = "";
            proc.stdout.on("data", data=>{
                combined += data.toString();
                const url = combined.match(/http:\/\/127\.0\.0\.1:\d+\/#[a-f0-9]{48}/);
                if (url) {
                    clearTimeout(timer);
                    resolve(url[0]);
                }
            });
            proc.once("exit",()=>{
                clearTimeout(timer);
                reject(Error(errorLog.join("")));
            });
        });
        return {proc,url,errorLog};
    } catch(e) {
        if (proc.exitCode === null) proc.kill();
        throw e;
    }
}

test("touch-only stock install, restart, readback, rollback and session shutdown", {timeout:120000}, async t=>{
    const root = fs.mkdtempSync(path.join(os.tmpdir(),"sheng-touch-test-"));
    t.after(()=>fs.rmSync(root,{recursive:true,force:true}));
    for (const name of ["start.py","sheng","web"]) {
        fs.cpSync(path.join(source,name),path.join(root,name),{recursive:true});
    }
    if (output) fs.mkdirSync(output,{recursive:true});
    let host = await launch(root);
    t.after(async ()=>{
        if (host.proc.exitCode===null && host.proc.signalCode===null) {
            const ended = once(host.proc,"exit");
            host.proc.kill();
            await ended;
        }
    });
    const browser = await chromium.launch({headless:true,executablePath:process.env.CHROMIUM_PATH || undefined});
    t.after(()=>browser.close());
    const context = await browser.newContext({viewport:{width:1200,height:800},hasTouch:true,locale:"zh-CN"});
    const page = await context.newPage();
    page.setDefaultTimeout(6500);
    const errors = [];
    page.on("pageerror", e=>errors.push(e.message));
    page.on("console", m=>{if (m.type()==="error") errors.push(m.text());});
    const client = await context.newCDPSession(page);
    const button = name=>page.locator('[data-action="'+name+'"]');
    const tap = name=>button(name).first().tap();
    const screen = name=>page.locator('body[data-screen="'+name+'"]').waitFor();
    const wait = ms=>new Promise(resolve=>setTimeout(resolve,ms));
    const open = async ()=>{
        await page.goto(host.url);
        assert.ok(!page.url().includes("#"));
    };
    const snapshot = async name=>{
        await page.evaluate(()=>document.fonts.ready);
        await wait(100);
        const geometry = await page.evaluate(()=>({
            width:document.documentElement.scrollWidth, expected:innerWidth,
            height:document.documentElement.scrollHeight, screen:innerHeight,
            overflow:[...document.querySelectorAll(".row-label, .opt, header, footer, .heading")].filter(
                n=>n.scrollWidth > n.clientWidth+2).map(n=>n.className),
        }));
        if (output) await page.screenshot({path:path.join(output,name+".png"),fullPage:true});
        assert.ok(geometry.width <= geometry.expected+1, name + " document overflows");
        assert.deepEqual(geometry.overflow,[], name + " inner clipping " + geometry.overflow);
        if (geometry.width>=1016 && geometry.screen>=800 && geometry.width/geometry.screen<=1.6) {
            assert.ok(geometry.height <= geometry.screen+3,name + " too tall "+geometry.height);
        }
    };
    const hold = async (ms,move=false)=>{
        const r = await page.locator("#hold").boundingBox();
        const point = {x:r.x+r.width/2, y:r.y+r.height/2};
        const send = (type,touchPoints)=>client.send("Input.dispatchTouchEvent",{type,touchPoints});
        await send("touchStart",[point]);
        await wait(ms);
        if (move) await send("touchMove",[{x:point.x-r.width, y:point.y}]);
        await send("touchEnd",[]);
    };
    const checkPhase = async id=>{
        await screen(id);
        assert.deepEqual(errors,[]);
    };
    await open();
    await checkPhase("plan");
    await tap("credits");
    assert.ok((await page.locator("dialog").innerText()).includes("yzddmr6"));
    await tap("dismiss");
    for (const [width,height] of [[1200,800],[1524,1016],[1016,1524],[820,1180],[390,844],[320,640],[1366,768],[1024,683]]) {
        await page.setViewportSize({width,height});
        await snapshot("plan-light-"+width);
        await tap("theme");
        await page.locator('body[data-theme="dark"]').waitFor();
        await snapshot("plan-dark-"+width);
        await tap("theme");
        await page.locator('body[data-theme="light"]').waitFor();
    }
    await page.setViewportSize({width:1200,height:800});
    const fake = execFileSync(process.env.PYTHON || "python3",["-B","-c",
        "from sheng.gpt import factory; import uuid,sys; sys.stdout.buffer.write(factory(None,uuid.uuid4(),sectors=128584704).pack())"
    ], {cwd:root});
    const importStock = async buffer=>{
        await tap("geometry");
        const waiting = page.waitForEvent("filechooser");
        await tap("choose-copy");
        await (await waiting).setFiles({name:"demo-gpt.bin", mimeType:"application/octet-stream", buffer});
    };
    const rejected = page.waitForResponse(r=>r.url().endsWith("/api/geometry") && r.status()===409);
    await importStock(Buffer.alloc(45056));
    await rejected;
    await page.locator("#notice").waitFor();
    assert.match(await page.locator("#notice").innerText(), /容量|GPT/);
    // Chromium may additionally log the expected HTTP conflict for the bad file.
    if (errors.length) {
        assert.equal(errors.length,1);
        assert.match(errors.shift(),/409 .Conflict./);
    }
    assert.equal(await page.locator("#capacity").inputValue(),"512");
    const rom = execFileSync(process.env.PYTHON || "python3",["-B","-c",
        "from tests.test_plan import rom_sample; import sys; sys.stdout.buffer.write(rom_sample())"
    ], {cwd:source});
    await importStock(rom);
    await page.locator("#rom-size").selectOption("1024");
    await tap("template-capacity");
    await page.locator('#capacity option[value="1024"][selected]').waitFor({state:"attached"});
    await importStock(fake);
    await page.locator('#capacity option[value="0"][selected]').waitFor({state:"attached"});
    assert.match(await page.locator("#capacity option:checked").innerText(),/526.68 GB/);
    await page.reload();
    await checkPhase("plan");
    assert.equal(await page.locator("#capacity").inputValue(),"0");
    for (const id of ["macos","windows","hyperos"]) {
        await tap("toggle:"+id);
        await page.locator('[data-action="toggle:'+id+'"][aria-checked="false"]').waitFor();
        await tap("review");
        await screen("review");
        if (id==="hyperos") assert.match(await page.locator("main").innerText(), /原用户分区将用于 macOS/);
        await tap("back");
        await tap("toggle:"+id);
        await page.locator('[data-action="toggle:'+id+'"][aria-checked="true"]').waitFor();
    }
    await page.locator("#capacity").selectOption("256");
    await page.locator('input[data-size="macos"][value="72"]').waitFor();
    await tap("minus:windows");
    await page.locator('input[data-size="windows"][value="68"]').waitFor();
    await tap("default:windows");
    await page.locator('[data-action="default:windows"][aria-pressed="true"]').waitFor();
    await tap("remember");
    await page.locator('[data-action="remember"][aria-checked="true"]').waitFor();
    await page.locator("#timeout").selectOption("3");
    await page.locator('#timeout option[value="3"][selected]').waitFor({state:"attached"});
    await tap("review");
    await checkPhase("review");
    await snapshot("review-light");
    await tap("layout");
    assert.ok((await page.locator("dialog").innerText()).includes("3094592"));
    await tap("dismiss");
    await tap("theme");
    await page.locator('body[data-theme="dark"]').waitFor();
    await screen("review");
    await snapshot("review-dark");
    await hold(180);
    await wait(200);
    await hold(170,true);
    await wait(2200);
    await checkPhase("review");
    assert.ok(!fs.readdirSync(path.join(root,".sessions")).some(n=>n.endsWith(".trial")));
    await hold(2200);
    await checkPhase("progress");
    await wait(440);
    assert.ok(await button("pause").isVisible(), "releasing the hold must not tap Pause");
    await tap("pause");
    await button("resume").waitFor();
    await snapshot("paused-dark");
    await page.reload();
    await button("resume").waitFor();
    await tap("resume");
    await button("pause").waitFor();
    const exit = once(host.proc,"exit");
    host.proc.kill("SIGKILL");
    await exit;
    await page.goto("about:blank");
    host = await launch(root);
    await open();
    await button("resume").waitFor();
    await tap("resume");
    await button("pause").waitFor();
    await snapshot("writing-dark");
    await checkPhase("done");
    assert.equal(await page.locator("body").getAttribute("data-theme"),"dark");
    await snapshot("done-dark");
    await tap("report");
    assert.match(await page.locator("dialog").innerText(), /sharky-boot.cfg/);
    await tap("dismiss");
    await tap("menu");
    await tap("select:macos");
    await tap("boot");
    await checkPhase("booted");
    assert.equal(await page.locator("main h2").innerText(),"macOS");
    await tap("menu");
    await checkPhase("boot");
    await snapshot("boot-dark");
    await checkPhase("booted");
    assert.equal(await page.locator("main h2").innerText(),"macOS");
    await tap("done");
    await tap("restore");
    await tap("reset");
    await checkPhase("plan");
    assert.ok(!fs.readdirSync(path.join(root,".sessions")).some(n=>n.endsWith(".trial")));
    // Exercise all three dual boots as complete installations as well.
    await tap("theme");
    await page.locator('body[data-theme="light"]').waitFor();
    for (const [disabled,width,height] of [["windows",1524,1016],["macos",820,1180],["hyperos",390,844]]) {
        await page.setViewportSize({width,height});
        await tap("toggle:"+disabled);
        await page.locator('[data-action="toggle:'+disabled+'"][aria-checked="false"]').waitFor();
        await tap("review");
        await checkPhase("review");
        await snapshot("dual-without-"+disabled);
        await page.locator("#hold").scrollIntoViewIfNeeded();
        await hold(2250);
        await checkPhase("done");
        await snapshot("installed-without-"+disabled);
        await tap("menu");
        await checkPhase("boot");
        assert.equal(await page.locator(".os-list li").count(),2);
        assert.equal(await button("select:"+disabled).count(),0);
        await tap("done");
        await tap("restore");
        await tap("reset");
        await checkPhase("plan");
        await tap("toggle:"+disabled);
        await page.locator('[data-action="toggle:'+disabled+'"][aria-checked="true"]').waitFor();
    }
    await tap("exit");
    const ended = once(host.proc,"exit");
    await tap("close");
    await screen("closed");
    const [code] = await ended;
    assert.equal(code,0);
    assert.deepEqual(host.errorLog,[]);
    assert.deepEqual(errors,[]);
});
