"""Race-condition probe: concurrent bookings for the same slot (should yield exactly one success)."""
import concurrent.futures as cf
import requests
from test_caldiy_api import API, get_slots, book


def test_concurrent_double_book(host_b):
    slot = get_slots("test_t1hostb", "30min")[-8]
    with cf.ThreadPoolExecutor(4) as ex:
        res = list(ex.map(lambda _: book("30min", slot), range(4)))
    ok = [r.json() for r in res if r.status_code == 200]
    for b in ok:
        host_b.post(f"{API}/bookings/{b['id']}/cancel", json={"reason": "TEST cleanup"})
    print("statuses", [r.status_code for r in res])
    assert len(ok) == 1, f"{len(ok)} bookings created for the same slot"
