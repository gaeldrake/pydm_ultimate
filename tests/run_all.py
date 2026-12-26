"""Lance toutes les suites, chacune dans son processus."""
import subprocess, sys, os
here = os.path.dirname(os.path.abspath(__file__))
suites = ["test_http_engine", "test_ftp_engine", "test_video_engine", "test_manager", "test_extra", "test_links", "test_services", "test_stress", "test_gui"]
rc = 0
for s in suites:
    r = subprocess.run([sys.executable, os.path.join(here, s + ".py")], capture_output=True, text=True, timeout=600)
    last = [l for l in r.stdout.splitlines() if l.strip().endswith("OK") and "/" in l][-1:] or ["(pas de résumé)"]
    print(f"{s:20s} {'OK ' if r.returncode == 0 else 'ÉCHEC'}  {last[0].strip()}")
    if r.returncode: rc = 1; print("\n".join(l for l in r.stdout.splitlines() if "FAIL" in l or "assert" in l.lower() or "Error" in l)[:1500])
sys.exit(rc)
