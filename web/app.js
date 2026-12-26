"use strict";
const $ = (selector, root = document) => root.querySelector(selector);
const $$ = (selector, root = document) => [...root.querySelectorAll(selector)];
const page = $("#page");
const dialog = $("#dialog");
const all = ["hyperos", "macos", "windows"];
const names = {hyperos:"HyperOS", macos:"macOS", windows:"Windows 11", boot:"启动分区", winpe:"安装暂存区"};
const paths = {
    up: "M5 15l7-7 7 7", down: "M5 9l7 7 7-7",
    right: "M4 12h16m-7-7 7 7-7 7", left: "M20 12H4m7-7-7 7 7 7",
    disk: "M3 6a9 4 0 1 0 18 0 9 4 0 1 0-18 0M3 6v12a9 4 0 1 0 18 0V6M3 12a9 4 0 0 0 18 0",
    options: "M2 6h4m6 0h10M2 18h11m6 0h3M6 6a3 3 0 1 0 6 0 3 3 0 1 0-6 0M13 18a3 3 0 1 0 6 0 3 3 0 1 0-6 0",
    check: "m5 12 5 5L20 7",
    moon: "M21 14A9.5 9.5 0 0 1 10 3a9.5 9.5 0 1 0 11 11Z",
    sun: "M7 12a5 5 0 1 0 10 0 5 5 0 1 0-10 0M12 1v2m0 18v2M1 12h2m18 0h2M4 4l1.5 1.5m13 13L20 20M4 20l1.5-1.5m13-13L20 4",
    info: "M2 12a10 10 0 1 0 20 0 10 10 0 1 0-20 0M12 11v5m0-9v.3",
    shield: "M12 2c3 2 5 3 9 3v6c0 5-4 9-9 11-5-2-9-6-9-11V5c4 0 6-1 9-3Zm-4 10 3 3 5-6",
    pause: "M8 5v14M16 5v14", repeat: "M3 11a9 9 0 1 1 2 7M3 4v7h7",
    close: "M6 6l12 12m0-12L6 18", play: "M6 4v16l13-8Z",
    tick: "M2 12a10 10 0 1 0 20 0 10 10 0 1 0-20 0m5 0 3 3 7-7"
};
const icon = n => `<svg aria-hidden="true" viewBox="0 0 24 24"><path d="${paths[n]}"/></svg>`;
const mark = n => `<span class="mark ${n}">${$("." + n, $("#marks").content).outerHTML}</span>`;
const gib = bytes => (bytes / 2**30).toFixed(1).replace(/\.0$/, "") + " GiB";
const label = v => v ? v + " 秒" : "关闭";
const timeoutChoices = [0, 3, 5, 10, 15, 30, 60];
const headline = (title, note) => `<div class="heading"><h1 id="title" tabindex="-1">${title}</h1><p>${note}</p></div>`;
const flag = (msg, warning=false) => `<div class="info${warning?" warn":""}">${icon(warning?"info":"shield")}<span>${msg}</span></div>`;
const btn = (action, title, type="primary") => `<button type="button" class="${type}" data-action="${action}">${title}</button>`;
const toggle = (action, title, checked) => `<button role="switch" class="toggle" data-action="${action}" aria-checked="${checked}" aria-label="${title}"></button>`;
const options = (key, values, current, format) => `<select id="${key}" aria-label="${key==="capacity"?"模拟盘容量":"自动启动"}">
    ${values.map(v=>`<option value="${v}" ${v===current?"selected":""}>${format(v)}</option>`).join("")}</select>`;

let session = location.hash.slice(1) || sessionStorage.getItem("sheng");
if (location.hash) {
    sessionStorage.setItem("sheng", session);
    history.replaceState(null, "", location.pathname);
}
let current, preview, screen = "init", busy = false, usb = false;
let order = [...all], theme = localStorage.getItem("theme") === "dark" ? "dark" : "light";
let pollTimer, noteTimer, holding, bootTimer, selected;
let consumeRelease = false;
let editing = {systems: [...all], sizes: {}, default: "macos", theme, timeout: 5, remember_last: false};

async function api(action, body = {}) {
    let response;
    const raw = action === "geometry";
    const headers = {"Content-Type":raw?"application/octet-stream":"application/json", "X-Sheng-Session":session};
    if (raw) headers["X-Sheng-Stock"] = current.source;
    try {
        response = await fetch("/api/" + action, {
            method:"POST", headers, body:raw?body:JSON.stringify(body), signal:AbortSignal.timeout(12000)
        });
    } catch {
        throw Error("连接已中断，检查电脑与 USB 后重试。");
    }
    const result = await response.json();
    if (!response.ok) throw Error(result.error || "该操作未完成");
    return result;
}

function notify(message) {
    const toast = $("#notice");
    toast.textContent = message;
    toast.hidden = false;
    clearTimeout(noteTimer);
    noteTimer = setTimeout(()=>toast.hidden = true, 3200);
}

function applyTheme() {
    document.body.dataset.theme = theme;
    $("#theme").innerHTML = icon(theme === "light" ? "moon" : "sun");
    $("#theme").title = theme === "light" ? "夜间主题" : "日间主题";
}

function show(name, step, html) {
    const moved = name !== screen;
    screen = name;
    document.body.dataset.screen = name;
    $$(".steps li").forEach((li,i) => {
        if (i === step) li.setAttribute("aria-current","step");
        else li.removeAttribute("aria-current");
    });
    page.innerHTML = html;
    if (moved) {
        $("#notice").hidden = true;
        window.scrollTo({top:0});
        $("#title")?.focus({preventScroll:true});
    }
}

async function change(settings) {
    const result = await api("preview", {source:current.source, settings});
    preview = result;
    editing = result.settings;
    renderPlan();
}

function systemRow(key, i) {
    const included = editing.systems.includes(key);
    const chosen = editing.default === key;
    return `<li class="row glass ${included?"":"inactive"}" data-key="${key}">
        <button class="row-label" data-action="default:${key}" aria-label="设 ${names[key]} 为默认系统" aria-pressed="${chosen}" ${included?"":"disabled"}>
            ${mark(key)}<span>${names[key]}</span>
            ${chosen ? '<span class="default">默认</span><i class="default-dot"></i>' : ""}
        </button>
        <div class="arrows">
            <button data-action="up:${key}" aria-label="上移 ${names[key]}" ${!included || !i?"disabled":""}>${icon("up")}</button>
            <button data-action="down:${key}" aria-label="下移 ${names[key]}" ${!included || i >= editing.systems.length-1?"disabled":""}>${icon("down")}</button>
        </div>
        <div class="trailing">${toggle("toggle:"+key,names[key],included)}</div>
    </li>`;
}

function quantity(key) {
    const n = editing.sizes[key];
    const max = preview.limits[key];
    return `<div class="opt"><span>${names[key]}</span><div class="quantity">
        <button data-action="minus:${key}" aria-label="减小 ${names[key]} 分区" ${n<=64?"disabled":""}>−</button>
        <input type="number" inputmode="numeric" min="64" max="${max}" value="${n}" data-size="${key}" aria-label="${names[key]} 容量 GiB">
        <span>GiB</span><button data-action="plus:${key}" aria-label="增大 ${names[key]} 分区" ${n>=max?"disabled":""}>+</button>
    </div></div>`;
}

function capacityLabel() {
    return current.capacity === null ? (current.disk_bytes/1e9).toFixed(2)+" GB · GPT" : current.capacity+" GB";
}

function renderPlan() {
    const rest = preview.tail[0];
    const capacities = current.capacity===null ? [0,...current.capacities] : current.capacities;
    const adjustable = ["macos","windows"].filter(x=>x in editing.sizes);
    const reserved = preview.tail.filter(p=>["boot","winpe"].includes(p.owner)).reduce((sum,p)=>sum+p.bytes,0);
    order = editing.systems.concat(all.filter(key=>!editing.systems.includes(key)));
    show("plan", 0, `
        ${headline("选择安装系统", "小米平板 6S Pro 12.4　·　sheng　/　SM8550")}
        <div class="headings"><span>已选 ${editing.systems.length} 项 · 轻点名称设为默认</span>
          <div class="labels"><span>启动顺序</span><span>启用</span></div></div>
        <ul class="os-list">${order.map(systemRow).join("")}</ul>
        <div class="settings">
          <section class="glass panel">
            <div class="split"><h2>${icon("disk")}分区容量</h2>${btn("balance","自动分配","small")}</div>
            ${adjustable.map(quantity).join("")}
            <div class="opt"><span>${names[rest.owner]}</span><span class="muted" id="rest">剩余 ${gib(rest.bytes)}</span></div>
            ${adjustable.length === 1 ? `<div class="opt"><span>${reserved>2**30?"启动与暂存":"启动分区"}</span><span class="muted">${gib(reserved)}</span></div>` : ""}
          </section>
          <section class="glass panel">
            <div class="split"><h2>${icon("options")}启动设置</h2>${btn("geometry","读取 GPT 副本","small")}</div>
            <label class="opt">模拟盘容量${options("capacity",capacities,current.capacity??0,v=>v?v+" GB":capacityLabel())}</label>
            <label class="opt">自动启动${options("timeout",timeoutChoices,editing.timeout,label)}</label>
            <div class="opt">记住上次启动的系统${toggle("remember","记住上次启动的系统",editing.remember_last)}</div>
          </section>
        </div>
        <footer class="actions">
          <div>${flag("仅写入电脑模拟盘，不更改平板")}
            <p class="muted">${preview.external_winpe ? "三系统占满 32 项，Windows 使用外部安装源演练。" : "基于原厂 HyperOS 布局，核对后再开始演练。"}</p>
          </div>
          ${btn("review","核对方案"+icon("right"))}
        </footer>`);
}

function diagram(work) {
    const tail = work.tail;
    const info = {boot:"EFI", winpe:"暂存"};
    return `<section class="panel glass storage">
        <div class="split"><h2>${icon("disk")}分区布局</h2><span class="muted">${capacityLabel()} · ${28+tail.length} / 32 项</span></div>
        <div class="bar" aria-hidden="true">${tail.map(p=>`<i data-owner="${p.owner}"></i>`).join("")}</div>
        <div class="legend">${tail.map(p=>`<span><i data-owner="${p.owner}"></i>${info[p.owner] || names[p.owner]} <b>${gib(p.bytes)}</b></span>`).join("")}</div>
        <div class="split bottom"><span class="muted">原 userdata · ${gib(work.stock_bytes)}</span>${btn("layout","查看扇区明细","small")}</div>
    </section>`;
}

function drawBar(work) {
    $$(".bar i").forEach((node, i) => node.style.flexGrow = work.tail[i].bytes / work.stock_bytes * 100);
}

function renderReview() {
    const android = editing.systems.includes("hyperos");
    show("review", 1, `
      ${headline("核对首装方案", editing.systems.map(key=>names[key]).join("　+　"))}
      ${diagram(preview)}
      <section class="glass panel checklist">
        <h2>${icon("shield")}数据影响</h2>
        <div><b>保留</b><p>前 28 个分区的位置不变。${android?"保留 HyperOS 系统文件。":"保留原厂系统分区，菜单中移除 HyperOS。"}</p></div>
        <div class="warn"><b>清空</b><p>原 userdata 的全部数据和 metadata 加密元数据。${android?"保留 HyperOS 也会丢失原用户文件。":"原用户分区将用于 macOS。"}</p></div>
        <div><b>启动</b><p>默认 ${names[editing.default]} · ${editing.timeout?label(editing.timeout)+"后自动启动":"手动选择"}${editing.remember_last?" · 记住上次选择":""}</p></div>
      </section>
      ${flag(preview.external_winpe ? "第 32 项为 macOS，Windows 仅模拟外部安装，不能使用旧版分区脚本。" : "演练使用测试卷，不含可启动的系统镜像。")}
      <footer class="actions">
        ${btn("back",icon("left")+"返回修改","ghost")}
        <button id="hold" class="primary" aria-label="长按 2 秒开始演练"><i></i><span>长按 2 秒开始演练</span></button>
      </footer>
      <p class="muted centered">全程仅写电脑模拟盘，松开即取消。</p>`);
    drawBar(preview);
}

function modal(title, contents, actions = btn("dismiss","知道了")) {
    cancelHold();
    stopCountdown();
    $("#sheet").innerHTML = `<h2 id="dialogTitle">${title}</h2>${contents}<footer class="actions">${actions}</footer>`;
    dialog.showModal();
}

function details() {
    const work = current.review || preview;
    modal("分区明细", `
        <p>逻辑扇区大小为 4 KiB。对齐后不足 1 MiB 的尾部空间并入最后一个分区。</p>
        <table><thead><tr><th>序号</th><th>分区</th><th>起始 LBA</th><th>截止 LBA</th></tr></thead>
        <tbody>${work.tail.map(p=>`<tr><td>${p.slot}</td><td>${p.name}</td><td>${p.first}</td><td>${p.last}</td></tr>`).join("")}</tbody></table>
        <p class="muted">原厂 GPT · SHA-256</p><code>${work.input_sha256}</code>
        <p class="muted">目标 GPT · SHA-256</p><code>${work.target_sha256}</code>`);
}

function renderProgress() {
    const {count, stages, phase, error} = current;
    const percent = Math.floor(count * 100 / stages.length);
    const paused = phase === "paused", blocked = phase === "blocked";
    const title = blocked ? "校验未通过" : paused ? "首装演练已暂停" : phase === "pausing" ? "正在保存断点" : "正在安装到模拟盘";
    const note = paused || blocked ? "已保留原厂模拟盘，可还原后重新规划" :
                 usb ? "请保持电脑运行和 USB 连接" : "按阶段写入并回读文件，未操作真实设备";
    if (screen === "progress" && phase === "installing" && $(".progress.running")) {
        $(".progress-label h2").textContent = count + " / " + stages.length + " 步已验证";
        $(".progress-label strong").textContent = percent + "%";
        $("progress").value = count;
        $$(".progress li").forEach((row,i)=>{
            row.className = i<count ? "finished" : i===count ? "working" : "";
            $("i",row).innerHTML = i<count ? icon("check") : String(i+1);
        });
        pollTimer = setTimeout(poll,200);
        return;
    }
    show("progress", 2, `
        ${headline(title, note)}
        <section class="glass panel progress ${phase==="installing"?"running":"stopped"}">
          <div class="progress-label"><h2>${count} / ${stages.length} 步已验证</h2><strong>${percent}%</strong></div>
          <progress aria-label="已完成" value="${count}" max="${stages.length}"></progress>
          <ol>${stages.map((s,i)=>`<li class="${i<count?"finished":i===count?"working":""}">
            <i>${i<count?icon("check"):i+1}</i>${s}</li>`).join("")}</ol>
        </section>
        <footer class="actions">
          ${paused || blocked ? btn("restore","还原模拟盘","ghost") : '<span class="muted">暂停后可从最近一步继续。</span>'}
          ${paused || blocked ? (count<stages.length?btn("resume",icon("play")+(blocked?"重新校验":"继续演练")):"") :
            (phase==="pausing"?"":btn("pause",icon("pause")+"暂停演练","ghost"))}
        </footer>
        <p id="failure" role="alert" class="warn"></p>`);
    $("#failure").textContent = error;
    if (phase === "installing" || phase === "pausing") {
        pollTimer = setTimeout(poll, 200);
    }
}

function renderDone() {
    const r = current.result, menu = r.menu;
    show("done", 2, `
        ${headline("首装演练完成", "主备 GPT、测试卷与启动配置均已回读")}
        ${diagram(current.review)}
        <section class="glass panel checklist">
          <h2>${icon("tick")}验证结果</h2>
          <div><b>布局</b><p>核对了 ${r.protected_boundaries} 处保留分区边界，原厂模拟盘保持不变。</p></div>
          <div><b>引导</b><p>FAT32 中已读取 ${r.esp_files.length} 个文件，默认启动 ${names[menu.default]}。</p></div>
          <div><b>菜单</b><p>${menu.systems.map(s=>names[s]).join("　→　")}</p></div>
        </section>
        ${flag("仅完成模拟盘验证，平板系统和用户数据没有变化。")}
        <footer class="actions">
          ${btn("restore","还原模拟盘","ghost")}${btn("report","校验报告","simple")}
          ${btn("menu","试启动"+icon("right"))}
        </footer>`);
    drawBar(current.review);
}

function report() {
    const r = current.result;
    const hashes = {"目标 GPT": r.target_sha256, "sharky-boot.cfg": r.config_sha256, ...r.payloads};
    modal("校验报告", `<p>下列 SHA-256 对应本次文件盘演练。启动菜单从写入的 FAT32 目录重新读取。</p>
        <p>${r.scan==="allocated"?"已逐字节核对模拟盘所有已分配区段，包括写入区域间的空白。":"已核对所有写入窗口和分区首尾样本。当前环境不报告稀疏区段。"}</p>
        ${Object.entries(hashes).map(([key,val])=>`<p class="muted">${key}</p><code>${val}</code>`).join("")}
        <details><summary>启动文件清单 · ${r.esp_files.length} 项</summary>
            ${r.esp_files.map(file=>`<code>${file}</code>`).join("")}</details>`);
}

function stopCountdown() {
    clearInterval(bootTimer);
    bootTimer = undefined;
    const hint = $("#countdown");
    if (hint) hint.textContent = "轻点系统名称选择，确认后模拟启动";
}

function renderBoot(autoplay=true) {
    const menu = current.result.menu;
    if (autoplay) selected = (menu.remember_last && current.last) || menu.default;
    show("boot", 2, `
        ${headline("选择启动系统","模拟启动菜单　·　"+capacityLabel())}
        <ul class="os-list">${menu.systems.map(key=>`
          <li class="row glass ${selected===key?"selected":""}">
            <button class="row-label" data-action="select:${key}" aria-pressed="${key===selected}">
               ${mark(key)}<span>${names[key]}</span>
               ${key===menu.default?'<span class="default">默认</span>':""}
               ${key===selected?'<i class="default-dot"></i>':""}
            </button>
          </li>`).join("")}</ul>
        <p id="countdown" class="centered muted" aria-live="polite">轻点系统名称选择，确认后模拟启动</p>
        <footer class="actions">${btn("done","返回结果","ghost")}${btn("boot",icon("play")+"模拟启动")}</footer>`);
    if (autoplay && menu.timeout) {
        let left = menu.timeout;
        const tick = ()=>{
            if (left === 0) {
                stopCountdown();
                execute("boot");
            } else {
                $("#countdown").textContent = left-- + " 秒后自动模拟启动 " + names[selected] + " · 轻触任意位置取消";
            }
        };
        tick();
        bootTimer = setInterval(tick,1000);
    }
}

function renderBootResult() {
    show("booted", 2, `
        ${headline("模拟启动已验证", "仅检查引导入口，未重启真实平板")}
        <section class="panel glass boot-result">
          ${mark(current.last)}<h2>${names[current.last]}</h2><p class="muted">已核对分区位置与启动配置。</p>
        </section>
        <footer class="actions">${btn("done","返回结果","ghost")}${btn("menu","返回启动菜单")}</footer>`);
}

async function reflect(status) {
    // A restarted process uses a new loopback port with a new storage origin.
    if (screen === "init" && status.review) {
        theme = status.review.settings.theme;
        editing = status.review.settings;
        applyTheme();
    }
    current = status;
    if ("usb" in status) usb = status.usb;
    clearTimeout(pollTimer);
    if (current.phase === "ready") {
        await change({...editing, sizes:{}, theme});
    } else if (current.phase === "complete") {
        renderDone();
    } else {
        renderProgress();
    }
}

async function poll() {
    if (busy) {
        pollTimer = setTimeout(poll,200);
        return;
    }
    try {
        const status = await api("status");
        if (busy || screen !== "progress") return;
        if (status.count !== current.count || status.phase !== current.phase) await reflect(status);
        else pollTimer = setTimeout(poll,200);
    } catch (error) {
        disconnected(error);
    }
}

function disconnected(error) {
    clearTimeout(pollTimer);
    stopCountdown();
    if (dialog.open) dialog.close();
    show("offline", 0, `${headline("连接已暂停","请检查电脑上的首装助手是否仍在运行")}
        <section class="panel glass copy"><p id="reason"></p><p>如已结束会话，请重新运行原命令，再从新页面继续。</p></section>
        ${btn("reload","重新连接")}`);
    $("#reason").textContent = error.message;
}

async function execute(key) {
    if (busy || holding || !key) return;
    const [cmd, id] = key.split(":");
    busy = true;
    try {
        if (dialog.open) dialog.close();
        const job = {job:current?.job};
        switch (cmd) {
        case "reload":
            await reflect(await api("status"));
            break;
        case "theme":
            theme = theme === "light" ? "dark" : "light";
            localStorage.setItem("theme", theme);
            applyTheme();
            if (screen==="plan" || screen==="review") {
                const review = screen==="review";
                await change({...editing,theme});
                if (review) renderReview();
            }
            break;
        case "toggle": {
            const systems = editing.systems.filter(k=>k!==id);
            if (!editing.systems.includes(id)) systems.push(id);
            if (systems.length < 2) return notify("请至少选择两个系统。先开启另一项，再关闭当前项。");
            await change({...editing, systems, sizes:{}, default:systems.includes(editing.default)?editing.default:systems[0]});
            break;
        }
        case "up": case "down": {
            const systems = [...editing.systems];
            const i = systems.indexOf(id), j = i + (cmd==="up"?-1:1);
            if (i<0 || j<0 || j>=systems.length) break;
            [systems[i],systems[j]] = [systems[j],systems[i]];
            await change({...editing, systems});
            break;
        }
        case "default": await change({...editing,default:id}); break;
        case "balance": await change({...editing,sizes:{}}); break;
        case "remember": await change({...editing,remember_last:!editing.remember_last}); break;
        case "plus": case "minus": {
            const n = editing.sizes[id]+(cmd==="plus"?4:-4);
            await change({...editing,sizes:{...editing.sizes,[id]:Math.min(preview.limits[id],Math.max(64,n))}});
            break;
        }
        case "timeout": await change({...editing,timeout:Number(id)}); break;
        case "size": {
            const input = $('input[data-size="'+id+'"]');
            const n = Number(input.value);
            if (!Number.isInteger(n) || n < 64 || n > preview.limits[id]) {
                input.value = editing.sizes[id];
                return notify(names[id] + " 可分配 64 至 " + preview.limits[id] + " GiB");
            }
            await change({...editing, sizes:{...editing.sizes,[id]:n}});
            break;
        }
        case "geometry":
            modal("读取原厂 GPT 副本", `<p>选择一份 sheng 原厂布局的 gpt_both0.bin 副本。完整备份按实际扇区数演练，ROM 占位模板需选择模拟容量。分区大小会重新计算。</p>
                <p>仅将选中的 45,056 字节经本地连接交给这台电脑校验。只保存扇区数，不保存原始文件、磁盘标识或分区标识。</p>
                <p class="muted">无需读取平板磁盘。没有备份可以直接使用模拟容量。</p>
                <input type="file" id="stock-copy" hidden>`,
                btn("dismiss","取消","ghost")+btn("choose-copy","选择文件"));
            break;
        case "template-capacity":
            await reflect(await api("capacity",{capacity:Number($("#rom-size").value), source:current.source}));
            notify("已按原厂模板和所选模拟容量重新规划");
            break;
        case "capacity":
            await reflect(await api("capacity",{capacity:Number(id), source:current.source}));
            break;
        case "back": renderPlan(); break;
        case "review": renderReview(); break;
        case "layout": details(); break;
        case "pause": case "resume": await reflect(await api(cmd,job)); break;
        case "restore":
            modal("还原模拟盘？", "<p>将丢弃这次首装的模拟副本，重新使用原厂 HyperOS 文件盘。不会触碰平板数据。</p>",
                btn("dismiss","取消","ghost")+btn("reset","确认还原","danger"));
            break;
        case "reset": await reflect(await api("restore",job)); notify("已核对并还原原厂模拟盘"); break;
        case "report": report(); break;
        case "menu": renderBoot(); break;
        case "done": renderDone(); break;
        case "select": selected = id; renderBoot(false); break;
        case "boot":
            stopCountdown();
            current = await api("boot",{...job,system:selected});
            renderBootResult();
            break;
        case "credits":
            modal("关于与鸣谢", `<p>Sheng MultiBoot · 幻梦OuO</p>
                <p>仅对电脑上的合成文件盘执行演练。${usb?"通过 USB 显示本地触控页。":"当前为电脑本地演练。"}</p>
                <p>特别感谢 <a href="https://github.com/yzddmr6/onepluspad-2pro-macos" target="_blank" rel="noopener noreferrer">yzddmr6</a> 的一加平板 2 Pro 项目提供首装交互参考。</p>
                <p>分区与引导设计基于 SharkyWoA-sheng。源码见 <a href="https://github.com/zus12873/Sheng-MultiBoot" target="_blank" rel="noopener noreferrer">Sheng-MultiBoot</a>。</p>`);
            break;
        case "exit":
            if (["installing","pausing"].includes(current?.phase)) return notify("请先暂停当前演练");
            modal("结束会话？", "<p>本机服务将停止，下次运行同一条命令可重新打开演练记录。</p>",
                  btn("dismiss","取消","ghost")+btn("close","结束会话"));
            break;
        case "close":
            await api("exit");
            sessionStorage.removeItem("sheng");
            show("closed", 2, headline("会话已结束","可以关闭此页面。"));
            $("header").hidden = true;
            break;
        }
    } catch (error) {
        if (screen==="init" || screen==="offline") disconnected(error);
        else {
            notify(error.message);
            try { await reflect(await api("status")); } catch (e) { disconnected(e); }
        }
    } finally {
        busy = false;
        if (screen === "progress" && ["installing","pausing"].includes(current.phase)) {
            clearTimeout(pollTimer);
            pollTimer = setTimeout(poll,200);
        }
    }
}

function cancelHold() {
    if (!holding) return;
    const h = holding;
    holding = undefined;
    clearTimeout(h.timer);
    h.button.classList.remove("pressed");
    $("span", h.button).textContent = "长按 2 秒开始演练";
    if (h.ticket) api("cancel", {ticket:h.ticket}).catch(()=>{});
}

async function beginHold(button, pointer) {
    if (holding || busy || screen !== "review") return;
    const h = {button, pointer};
    holding = h;
    try {
        const start = await api("hold", {source:current.source, plan:preview.id, settings:preview.settings});
        if (h !== holding) {
            api("cancel", {ticket:start.ticket}).catch(()=>{});
            return;
        }
        h.ticket = start.ticket;
        button.classList.add("pressed");
        $("span",button).textContent = "保持按住，松开取消";
        h.timer = setTimeout(async ()=>{
            if (holding !== h || document.hidden || screen !== "review" || dialog.open) return cancelHold();
            // The finger may still be down when the next page appears. A synthetic
            // click on release must not hit Pause, Restore or another new control.
            consumeRelease = true;
            holding = undefined;
            busy = true;
            try {
                await reflect(await api("confirm",{ticket:h.ticket}));
            } catch (error) {
                notify(error.message);
                try { await reflect(await api("status")); } catch(e) { disconnected(e); }
            } finally {
                busy = false;
            }
        }, start.seconds*1000 + 40);
    } catch (error) {
        cancelHold();
        notify(error.message);
    }
}

document.addEventListener("pointerdown", event=>{
    if (event.isPrimary) consumeRelease = false;
    stopCountdown();
    $("#notice").hidden = true;
    if (holding && event.pointerId !== holding.pointer) return cancelHold();
    const button = event.target.closest("#hold");
    if (button && event.isPrimary && event.button === 0) {
        button.setPointerCapture(event.pointerId);
        beginHold(button,event.pointerId);
    }
});
document.addEventListener("pointermove", event=>{
    if (!holding || holding.pointer !== event.pointerId) return;
    const r = holding.button.getBoundingClientRect();
    if (event.clientX<r.left || event.clientX>r.right || event.clientY<r.top || event.clientY>r.bottom) cancelHold();
});
for (const event of ["pointerup","pointercancel","lostpointercapture"]) {
    document.addEventListener(event, e=>{ if (holding?.pointer === e.pointerId) cancelHold(); });
}
document.addEventListener("contextmenu", e=>{ if (e.target.closest("#hold")) e.preventDefault(); });
document.addEventListener("keydown", e=>{
    if (!e.repeat) consumeRelease = false;
    stopCountdown();
    if (e.key==="Escape") cancelHold();
    if (e.target.id==="hold" && ["Enter"," "].includes(e.key)) {
        e.preventDefault();
        if (!e.repeat) beginHold(e.target,"keyboard");
    }
    if (e.target.matches("input") && e.key==="Enter") e.target.blur();
});
document.addEventListener("keyup", e=>{
    if (holding?.pointer==="keyboard" && ["Enter"," "].includes(e.key)) cancelHold();
});
$("#page").addEventListener("focusout",e=>{ if (e.target.id==="hold") cancelHold(); });
window.addEventListener("blur",()=>{ cancelHold(); stopCountdown(); });
document.addEventListener("visibilitychange",()=>{ if (document.hidden) { cancelHold(); stopCountdown(); } });
document.addEventListener("click", event=>{
    if (consumeRelease) {
        event.preventDefault();
        consumeRelease = false;
        return;
    }
    const action = event.target.closest("[data-action]")?.dataset.action;
    if (action==="choose-copy") {
        $("#stock-copy").click();
        return;
    }
    execute(action);
});
async function useStock(file) {
    if (busy || !file || screen!=="plan") return;
    dialog.close();
    if (file.size !== 45056) return notify("需要完整的 45,056 字节原厂 GPT 副本");
    busy = true;
    try {
        const result = await api("geometry", file);
        if (result.template) {
            modal("原厂 ROM 模板已通过校验", `<p>此表中的 userdata 为零长度占位，不能据此推算平板实际容量。请选择本次演练的模拟容量。</p>
                <label class="opt">模拟容量<select id="rom-size">${current.capacities.map(n=>`<option value="${n}" ${n===(current.capacity||512)?"selected":""}>${n} GB</option>`).join("")}</select></label>`,
                btn("dismiss","取消","ghost")+btn("template-capacity","使用此容量"));
            return;
        }
        await reflect(result);
        notify("已按副本容量创建模拟盘，原始标识未保留");
    } catch(error) {
        notify(error.message);
    } finally {
        busy = false;
    }
}

document.addEventListener("change",event=>{
    const input = event.target;
    if (input.id==="stock-copy") return useStock(input.files[0]);
    if (input.dataset.size) execute("size:"+input.dataset.size);
    if (["capacity","timeout"].includes(input.id)) execute(input.id+":"+input.value);
});
applyTheme();
execute("reload");
