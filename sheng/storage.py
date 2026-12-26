"""Private, application-owned regular files only. No user-selectable disk path."""
from __future__ import annotations

from contextlib import contextmanager
import json
import os
from pathlib import Path
import re
import stat
import tempfile
from uuid import UUID

from .gpt import BLOCK, CAPACITIES, Invalid, digest, disk_size, require
from .plan import canonical

MIB = 1 << 20
NAMES = re.compile(r"(?:state\.json|session\.lock|[a-f0-9]{32}\.(?:stock|trial|backup|choice))")


def sparse(file, size):
    require(size in {disk_size(gb) for gb in CAPACITIES}, "不允许的模拟盘大小")
    if os.name == "nt":
        import ctypes
        import msvcrt
        returned = ctypes.c_uint32()
        ok = ctypes.windll.kernel32.DeviceIoControl(
            ctypes.c_void_p(msvcrt.get_osfhandle(file.fileno())), 0x900c4, None, 0,
            None, 0, ctypes.byref(returned), None)  # FSCTL_SET_SPARSE
        require(ok, "模拟盘需要支持稀疏文件的本地 NTFS 卷")
    else:
        file.truncate(16 * MIB)
        require(os.fstat(file.fileno()).st_blocks * 512 < MIB, "模拟盘需要支持稀疏文件的本地磁盘")
    file.truncate(size)


def _plain(st):
    return (stat.S_ISREG(st.st_mode) and st.st_nlink == 1 and
            not (getattr(st, "st_file_attributes", 0) & 0x400))


def read_at(file, offset, length):
    require(offset >= 0 and 0 < length <= 4*MIB and offset+length <= os.fstat(file.fileno()).st_size,
            "读取窗口越过模拟盘边界")
    file.seek(offset)
    data = file.read(length)
    require(len(data) == length, "模拟盘读取不完整")
    return data


def write_at(file, offset, data):
    require(offset % BLOCK == 0 and offset >= 0 and 0 < len(data) <= 4*MIB and
            len(data) % BLOCK == 0 and offset+len(data) <= os.fstat(file.fileno()).st_size,
            "写入窗口越过模拟盘边界或未对齐")
    file.seek(offset)
    require(file.write(data) == len(data), "模拟盘写入不完整")


def durable(file):
    file.flush()
    os.fsync(file.fileno())


class Storage:
    """All names are internal constants or random UUIDs. Lock is held for server lifetime."""
    def __init__(self, directory: Path):
        self.root = directory
        self.root.mkdir(mode=0o700, exist_ok=True)
        st = self.root.lstat()
        require(stat.S_ISDIR(st.st_mode) and not (getattr(st, "st_file_attributes", 0) & 0x400),
                "拒绝链接或重解析目录")
        if os.name != "nt":
            require(st.st_uid == os.getuid() and not st.st_mode & 0o022,
                    "模拟目录需要由当前用户独占写入")
        self.identity = (st.st_dev, st.st_ino)
        self.lock = None

    def path(self, name):
        current = self.root.lstat()
        require((current.st_dev, current.st_ino) == self.identity and NAMES.fullmatch(name),
                "模拟目录已改变或文件名无效")
        return self.root / name

    @staticmethod
    def name(identifier, role):
        require(type(identifier) is str and re.fullmatch("[0-9a-f]{32}", identifier) and
                UUID(hex=identifier).version == 4 and role in ("stock", "trial", "backup", "choice"),
                "模拟盘或事务标识不正确")
        return identifier + "." + role

    def exists(self, name):
        try:
            st = self.path(name).lstat()
        except FileNotFoundError:
            return False
        require(_plain(st), "拒绝硬链接、符号链接或非普通文件")
        return True

    def __enter__(self):
        name = "session.lock"
        if not self.exists(name):
            try:
                fd = os.open(self.path(name), os.O_CREAT | os.O_EXCL | os.O_RDWR, 0o600)
                os.close(fd)
            except FileExistsError:
                pass
        self.lock = self.open(name, writable=True)
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(self.lock.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(self.lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as e:
            self.lock.close()
            self.lock = None
            raise Invalid("已有首装助手在运行，请使用已打开的页面") from e
        return self

    def __exit__(self, *_):
        self.lock.close()
        self.lock = None

    def open(self, name, *, writable=False):
        require(not writable or name.endswith(".trial") or name == "session.lock",
                "只允许写入演练副本")
        path = self.path(name)
        before = path.lstat()
        require(_plain(before), "文件类型不符合要求")
        flags = os.O_RDWR if writable else os.O_RDONLY
        flags |= getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0) | getattr(os, "O_NONBLOCK", 0)
        fd = os.open(path, flags)
        try:
            after = os.fstat(fd)
            require(_plain(after) and os.path.samestat(before, after), "打开期间文件已被替换")
            return os.fdopen(fd, "r+b" if writable else "rb")
        except BaseException:
            os.close(fd)
            raise

    def _sync_directory(self):
        if os.name != "nt":
            fd = os.open(self.root, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
            try:
                os.fsync(fd)
            finally:
                os.close(fd)

    @contextmanager
    def new(self, name):
        """Publish only fully synchronized files. Only the journal can be replaced."""
        require(self.lock is not None, "请先锁定演练目录")
        path = self.path(name)
        require(not self.exists(name) or name == "state.json", "同名模拟文件已存在")
        fd, temporary = tempfile.mkstemp(prefix=".pending-", dir=self.root)
        try:
            with os.fdopen(fd, "w+b") as file:
                yield file
                durable(file)
            require(self.path(name) == path and (not self.exists(name) or name == "state.json"),
                    "保存期间文件路径发生变化")
            os.replace(temporary, path)
            self._sync_directory()
        finally:
            Path(temporary).unlink(missing_ok=True)

    def store_once(self, name, data):
        if not self.exists(name):
            with self.new(name) as file:
                file.write(data)
        self.check(name, data)

    def check(self, name, data):
        with self.open(name) as file:
            require(file.read(len(data)+1) == data, "模拟备份或启动记录校验失败")

    def save(self, value):
        raw = canonical({"data": value, "sha256": digest(canonical(value))})
        require(len(raw) <= 16384, "演练记录过长")
        with self.new("state.json") as f:
            f.write(raw)

    def load(self):
        if not self.exists("state.json"):
            return None
        with self.open("state.json") as f:
            raw = f.read(16385)
        require(len(raw) <= 16384, "演练记录长度不正确")
        try:
            record = json.loads(raw)
            require(raw == canonical(record) and record.keys() == {"data", "sha256"} and
                    type(record["data"]) is dict and record["sha256"] == digest(canonical(record["data"])), "演练记录摘要异常")
        except (KeyError, TypeError, ValueError, AttributeError, RecursionError) as e:
            raise Invalid("演练记录损坏，已停止加载") from e
        return record["data"]

    def retire(self, name):
        """Remove only an old, known session file after a new journal has committed."""
        require(name.endswith((".trial", ".stock", ".backup", ".choice")) and self.lock is not None,
                "不允许移除此文件")
        if self.exists(name):
            self.path(name).unlink()


def scan_allocated(file, size, expected):
    """Check written bytes and zero padding between them without reading sparse holes.

    On filesystems without extent reporting the transaction still verifies every
    managed write and sentinel individually. Report that distinction to the UI.
    Call on a separate, read-only stream: lseek changes the descriptor offset.
    """
    import errno

    st = os.fstat(file.fileno())
    require(st.st_size == size, "无法核对模拟盘长度")
    if not all(hasattr(os, name) for name in ("SEEK_DATA", "SEEK_HOLE", "pread")):
        return "samples"
    if hasattr(st, "st_blocks"):
        require(st.st_blocks * 512 <= 512*MIB, "分配空间超出模拟盘预期，停止写入")
    offset = scanned = 0
    fd = file.fileno()
    windows = sorted(expected)
    while offset < size:
        try:
            begin = os.lseek(fd, offset, os.SEEK_DATA)
            end = os.lseek(fd, begin, os.SEEK_HOLE)
        except OSError as error:
            if error.errno in (errno.EINVAL, errno.ENOTSUP, errno.ENOSYS):
                return "samples"
            if error.errno == errno.ENXIO:
                break
            raise
        require(offset <= begin < end <= size, "模拟盘的已分配区段异常")
        if begin == 0 and end == size:
            return "samples"  # Some filesystems conservatively return a dense file.
        scanned += end - begin
        require(scanned <= 512*MIB, "模拟盘的已分配区段过大")
        while begin < end:
            limit = min(begin + 2*MIB, end)
            wanted = bytearray(limit - begin)
            for start, data in windows:
                if start >= limit:
                    break
                a, b = max(begin, start), min(limit, start + len(data))
                if a < b:
                    wanted[a-begin:b-begin] = data[a-start:b-start]
            require(os.pread(fd, len(wanted), begin) == wanted, "发现演练窗口以外的数据变化")
            begin = limit
        offset = end
    return "allocated"
