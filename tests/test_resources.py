from oe import resources

VM = """Mach Virtual Memory Statistics: (page size of 16384 bytes)
Pages free:                                   326082.
Pages active:                                 460687.
Pages inactive:                               493868.
Pages speculative:                              1080.
Pages purgeable:                               17888.
"""


def test_available_gb_reads_vm_stat():
    got = resources.available_gb(VM)
    assert abs(got - (326082 + 493868 + 1080 + 17888) * 16384 / 1e9) < 1e-9


def test_workers_leave_the_reserve_free():
    assert resources.workers(default=6, avail=12.0) == 1   # 12 − 6 = 6 GB: room for one
    assert resources.workers(default=6, avail=16.0) == 2
    assert resources.workers(default=2, avail=40.0) == 2   # never above the cap
    assert resources.workers(default=2, avail=3.0) == 1    # always at least one


def test_default_cap_is_half_the_cores(monkeypatch):
    monkeypatch.delenv("OE_WORKERS", raising=False)
    monkeypatch.setattr(resources.os, "cpu_count", lambda: 12)
    assert resources.workers(avail=100.0) == 6   # plenty of RAM: half of 12 cores
    assert resources.workers(avail=17.0) == 2    # RAM decides: (17 − 6) // 5
