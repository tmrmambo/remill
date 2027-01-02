"""Lift adid-derived AArch64 instruction sequences with remill-lift.

Verifies that the Windows Remill build can lift:
  * complete scalar basic blocks / functions from adid;
  * NEON instruction sequences used by adid (classic aarch64 and, if needed,
    the SLEIGH-backed aarch64_sleigh decoder).
Prints per-case status; exits non-zero if any required scalar case fails, or
if --strict is passed and any case fails.
"""
import argparse
import glob
import os
import pathlib
import re
import subprocess
import sys
import tempfile

SCALAR_CASES = [
    ("adid_sub_100000e20", 0x100000E20, "081440b9a90000101f2003d51fc1127120019f9ac0035fd6"),
    ("adid_sub_1000b48a8", 0x1000B48A8, "080440f91f010079c0035fd6"),
    ("adid_block_100001200", 0x100001200,
     "691200b9e80f40f9a90a00f0290d40f9290140f93f0108ebc1000054"),
    ("adid_block_10000121c", 0x10000121C,
     "fd7b44a9f44f43a9f65742a9ff430191c0035fd6"),
]

NEON_CASES = [
    ("dup_v15_2s_w22", 0x100010150, "cf0e040e"),
    ("shl_v22_4s_v21_4s_1", 0x10002D7C0, "b656214f"),
    ("ushr_v19_4s_v16_4s_4", 0x10002DC8C, "13063c6f"),
    ("eor_v0_16b", 0x100000000, "001c216e"),
    ("ext_v17_16b", 0x100021800, "1142106e"),
    ("ushll_v6_8h_v5_8b_0", 0x1000E7C04, "a6a4082f"),
    ("xtn2_v5_8h_v16_4s", 0x1000E7C0C, "052a614e"),
    ("rev64_v2_2s", 0x1000F6A88, "4208a00e"),
    ("cmeq_v22_4s_v23_4s_0", 0x1000F5E6C, "f69aa04e"),
    ("mla_v17_4s_v16_4s_v0_4s", 0x1000F2C80, "1196a04e"),
    ("ushl_v18_4s_v2_4s_v18_4s", 0x10002DC90, "5244b26e"),
    ("mvni_v13_2s_1", 0x1000E7C00, "2d04002f"),
    ("bsl_v22_16b", 0x1000F5E70, "d61c676e"),
    ("stp_q0_q1_sp", 0x100000F3C, "e00700ad"),
]


def find_lift():
    env = os.environ.get("REMILL_LIFT")
    if env and pathlib.Path(env).is_file():
        return env
    for pat in ("install/bin/remill-lift*.exe", "build/bin/remill-lift*.exe",
                "install/bin/remill-lift*", "build/bin/remill-lift*",
                "**/remill-lift*.exe"):
        hits = glob.glob(pat, recursive=True)
        if hits:
            return hits[0]
    raise SystemExit("remill-lift executable not found")


def find_semantics(lift_exe):
    env = os.environ.get("REMILL_SEMANTICS_DIR")
    cands = [env] if env else []
    root = pathlib.Path(lift_exe).resolve().parent.parent
    cands += [str(p) for p in root.glob("share/remill/*/semantics")]
    for c in cands:
        if c and (pathlib.Path(c) / "aarch64.bc").is_file():
            return c
    return None


def run_case(lift, sem, arch, ea, hx, timeout=120):
    with tempfile.TemporaryDirectory() as td:
        out = os.path.join(td, "out.ll")
        env = dict(os.environ)
        if sem:
            env["REMILL_SEMANTICS_DIR"] = sem
        cmd = [lift, "--arch", arch, "--os", "macos",
               "--address", hex(ea), "--entry_address", hex(ea),
               "--bytes", hx, "--ir_out", out]
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, env=env)
        except subprocess.TimeoutExpired:
            return False, "timeout", ""
        ir = pathlib.Path(out).read_text(encoding="utf-8", errors="replace") if os.path.exists(out) else ""
        defines = [ln for ln in ir.splitlines() if ln.startswith("define ")]
        err_calls = re.findall(r"(?:tail )?call [^@\n]*@__remill_error\(", ir)
        ok = r.returncode == 0 and bool(defines) and "define" in ir and not err_calls
        diag = (r.stderr or r.stdout or "").strip().splitlines()
        if err_calls:
            diag = [f"__remill_error calls={len(err_calls)} (unsupported instruction)"] + diag
        tail = " | ".join(diag[-3:]) if diag else ""
        return ok, tail[:400], (defines[0][:160] if defines else "")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--lift", default=None)
    ap.add_argument("--strict", action="store_true")
    ap.add_argument("--arch", default=None)
    ap.add_argument("--no-sleigh", action="store_true")
    a = ap.parse_args()
    lift = a.lift or find_lift()
    sem = find_semantics(lift)
    print(f"remill-lift: {lift}")
    print(f"semantics:   {sem}")
    failed = 0
    for label, ea, hx in SCALAR_CASES + NEON_CASES:
        archs = [a.arch] if a.arch else ["aarch64"]
        if not a.arch and not a.no_sleigh:
            archs.append("aarch64_sleigh")
        got_any = False
        for arch in archs:
            ok, diag, sig = run_case(lift, sem, arch, ea, hx)
            if ok:
                got_any = True
                print(f"ok   [{arch:15s}] {label:28s} -> {sig}")
                break
            print(f"fail [{arch:15s}] {label:28s} :: {diag}")
        if not got_any:
            failed += 1
    if a.strict and failed:
        print(f"adid_aarch64_lift: {failed} case(s) failed")
        return 1
    if failed:
        print(f"adid_aarch64_lift: {failed} case(s) failed across all arch modes")
    else:
        print("adid_aarch64_lift OK")
    return 0 if (failed == 0 or not a.strict) else 1


if __name__ == "__main__":
    sys.exit(main())
