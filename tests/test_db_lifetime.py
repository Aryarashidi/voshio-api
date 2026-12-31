"""Regression: connections close deterministically on success and exception."""
import os,tempfile,gc
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
os.environ["DATA_DIR"]=tempfile.mkdtemp(prefix="voshio-db-regression-")
from app import db
def count_fds():
    if os.name!="nt":return len(list(Path("/proc/self/fd").iterdir()))
    import ctypes
    from ctypes import wintypes
    k=ctypes.WinDLL("kernel32",use_last_error=True)
    k.GetCurrentProcess.restype=wintypes.HANDLE
    k.GetProcessHandleCount.argtypes=[wintypes.HANDLE,ctypes.POINTER(wintypes.DWORD)]
    n=wintypes.DWORD()
    if not k.GetProcessHandleCount(k.GetCurrentProcess(),ctypes.byref(n)):raise OSError(ctypes.get_last_error())
    return n.value
with db() as c:
    c.execute("PRAGMA journal_mode=WAL")
    c.execute("CREATE TABLE sample (n INTEGER)")
baseline=count_fds()
gc.disable()
try:
    def work(n):
        for i in range(1000):
            with db() as c:
                c.execute("SELECT COUNT(*) FROM sample").fetchone()
        return n
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert list(pool.map(work,range(2)))==[0,1]
        baseline=count_fds()
        assert list(pool.map(work,range(2)))==[0,1]
        assert count_fds()<=baseline+2
    with db() as c:c.execute("INSERT INTO sample VALUES (1)")
    try:
        with db() as c:
            c.execute("INSERT INTO sample VALUES (2)")
            raise ValueError("test rollback")
    except ValueError: pass
    with db() as c:assert c.execute("SELECT n FROM sample").fetchall()[0][0]==1 and c.execute("SELECT COUNT(*) FROM sample").fetchone()[0]==1
    after=count_fds()
    assert after<=baseline+2,(baseline,after)
    try:
        c.execute('SELECT 1')
        raise AssertionError('connection still open')
    except __import__('sqlite3').ProgrammingError:pass
    print("PASS: 4000 concurrent SQLite operations, transaction commit/rollback; file descriptors",baseline,"->",after)
finally:gc.enable()
