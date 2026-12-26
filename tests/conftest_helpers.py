"""Petit harnais de test sans dépendance (pas de pytest requis)."""
import asyncio, os, sys, time, traceback

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

RESULTS = []

def run_tests(tests, setup=None):
    for t in tests:
        name = t.__name__
        t0 = time.time()
        try:
            if setup: setup()
            if asyncio.iscoroutinefunction(t):
                asyncio.run(asyncio.wait_for(t(), 60))
            else:
                t()
            RESULTS.append((name, True, "", time.time()-t0))
            print(f"  PASS  {name}  ({time.time()-t0:.1f}s)")
        except Exception as e:
            tb = '\n'.join(l for l in traceback.format_exc().splitlines() if 'tests/' in l or l.startswith(('Assertion','  assert','    assert')) or 'Error' in l)
            RESULTS.append((name, False, tb, time.time()-t0))
            print(f"  FAIL  {name}\n{tb}")
    bad = [r for r in RESULTS if not r[1]]
    print(f"\n{len(RESULTS)-len(bad)}/{len(RESULTS)} OK")
    return 1 if bad else 0
