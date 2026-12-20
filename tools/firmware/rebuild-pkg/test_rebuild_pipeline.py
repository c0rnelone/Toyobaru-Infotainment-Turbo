#!/usr/bin/env python3
"""test_rebuild_pipeline.py — end-to-end offline suite for the rebuild pipeline.

Exercises analyze → rebuild → verify → negative gates on a synthetic fixture
package (fixture.py) via the real CLIs (subprocess). No firmware corpus, no
hardware, no network. This is the suite that runs in CI
(.github/workflows/offline-tests.yml).

Usage:
  python3 test_rebuild_pipeline.py

Exit 0 when every step passes, 1 otherwise.
"""
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from rebuild_pkg import atomic_output
from fixture import build_fixture  # noqa: E402
from pkgfmt import HLX_NAME, parse_header_region  # noqa: E402

PY = sys.executable
RESULTS = []


def step(name, ok, detail=""):
    RESULTS.append((name, ok, detail))
    print("  [%s] %s%s" % ("ok" if ok else "FAIL", name,
                           (" — " + detail) if detail else ""))


def run(script, *args):
    cmd = [PY, os.path.join(HERE, script)] + list(args)
    p = subprocess.run(cmd, capture_output=True, text=True)
    return p.returncode, p.stdout, p.stderr


def main():
    tmp = tempfile.mkdtemp(prefix="rebuild-pipeline-")
    try:
        pkg = os.path.join(tmp, "fixture.pkg")
        facts = build_fixture(pkg)

        # 1. analyze (structure + JSON)
        analysis = os.path.join(tmp, "analysis.json")
        rc, out, err = run("analyze_pkg.py", "--pkg", pkg, "--json", analysis,
                           "--quiet")
        step("analyze exits 0", rc == 0, err.strip()[:120])
        data = json.load(open(analysis, encoding="utf-8")) if rc == 0 else {}
        step("gates pass on fixture", data.get("gates", {}).get("ok") is True)
        step("header_size matches", data.get("header_size") == facts["header_size"],
             "%s vs %s" % (data.get("header_size"), facts["header_size"]))
        step("3 groups", [g["name"] for g in data.get("groups", [])]
             == ["GROUPA", "GROUPB", "GROUPC"])
        counts = {g["name"]: len(g["entries"]) for g in data.get("groups", [])}
        step("entry counts 3/3/2", counts == {"GROUPA": 3, "GROUPB": 3, "GROUPC": 2},
             str(counts))
        hlxx = {g["name"]: g["has_hashlistex"] for g in data.get("groups", [])}
        step("hashlistex on A+B, absent on C",
             hlxx == {"GROUPA": True, "GROUPB": True, "GROUPC": False}, str(hlxx))
        step("ghost record listed", "ghost.bin"
             in [g for g in data["groups"] if g["name"] == "GROUPB"][0]
             ["hashlistex_records"])
        step("sign map lists fake.sign", "fake.sign" in data.get("sign_files", []))
        step("no trailing bytes", data.get("trailing_bytes") == 0)

        # 2. analyze --crc: statuses
        rc, out, err = run("analyze_pkg.py", "--pkg", pkg, "--crc", "--json",
                           os.path.join(tmp, "analysis_crc.json"), "--quiet")
        step("analyze --crc exits 0", rc == 0, err.strip()[:120])
        crcdata = json.load(open(os.path.join(tmp, "analysis_crc.json"),
                                 encoding="utf-8")) if rc == 0 else {}
        status = {}
        for g in crcdata.get("groups", []):
            for e in g.get("entries", []):
                status[e["name"]] = e.get("status")
        step("recorded data entries OK", all(status.get(n) == "OK" for n in
                                    ("alpha.bin", "beta.bin", "gamma.bin")),
             str(status))
        step("bzImage SENTINEL", status.get("bzImage") == "SENTINEL")
        step("HASHLISTEX entries NO_RECORD", status.get(HLX_NAME) == "NO_RECORD")
        step("fake.sign + delta.bin NO_RECORD (group without hashlistex)",
             status.get("fake.sign") == "NO_RECORD" and status.get("delta.bin") == "NO_RECORD")

        # 3. rebuild with one modified entry (beta.bin 200 -> 260 B)
        modfile = os.path.join(tmp, "beta_new.bin")
        with open(modfile, "wb") as f:
            f.write(b"B" * 260)
        rebuilt = os.path.join(tmp, "rebuilt.pkg")
        rc, out, err = run("rebuild_pkg.py", "--pkg", pkg, "--out", rebuilt,
                           "--mod", "beta.bin=" + modfile, "--quiet")
        step("rebuild exits 0", rc == 0, err.strip()[:120])
        step("output size = orig + 60",
             os.path.getsize(rebuilt) == os.path.getsize(pkg) + 60,
             "%d vs %d" % (os.path.getsize(rebuilt), os.path.getsize(pkg) + 60))

        # Output paths must never overwrite input bytes, including hard-link aliases.
        alias = os.path.join(tmp, "alias.pkg")
        os.link(pkg, alias)
        original = Path(pkg).read_bytes()
        rc, _, _ = run("rebuild_pkg.py", "--pkg", pkg, "--out", alias, "--quiet")
        step("package alias rejected with original intact", rc != 0 and Path(pkg).read_bytes() == original)

        rc, _, _ = run("rebuild_pkg.py", "--pkg", pkg, "--out", modfile,
                       "--mod", "beta.bin=" + modfile, "--quiet")
        step("modification input preserved", rc != 0 and Path(modfile).read_bytes() == b"B" * 260)

        before = Path(rebuilt).read_bytes()
        contents = set(os.listdir(tmp))
        try:
            with atomic_output(rebuilt) as output:
                output.write(b"incomplete")
                raise OSError("simulated write interruption")
        except OSError:
            pass
        step("interrupted write preserves destination and removes scratch file",
             Path(rebuilt).read_bytes() == before and set(os.listdir(tmp)) == contents)

        # 4. verify the rebuild against the original, with CRCs
        rc, out, err = run("verify_pkg.py", "--pkg", rebuilt, "--orig", pkg,
                           "--crc", "--quiet")
        step("verify --orig --crc PASS", rc == 0, (out + err).strip()[-200:])

        # structural expectations on the rebuilt package (header_size is
        # preserved by the recipe, so re-read the header from offset 0)
        with open(rebuilt, "rb") as f:
            hdr = f.read(facts["header_size"])
        _hs2, groups2 = parse_header_region(hdr)
        gmap = {g.name: {e.name: e for e in g.entries} for g in groups2}
        orig_off = {(g, e): o for (g, e), o in facts["offsets"].items()}
        step("beta grew to 260", gmap["GROUPA"]["beta.bin"].size == 260)
        step("gamma shifted +60",
             gmap["GROUPB"]["gamma.bin"].offset == orig_off[("GROUPB", "gamma.bin")] + 60)
        step("delta shifted +60",
             gmap["GROUPC"]["delta.bin"].offset == orig_off[("GROUPC", "delta.bin")] + 60)
        step("hashlistex sizes unchanged",
             gmap["GROUPA"][HLX_NAME].size == facts["hlx_sizes"]["GROUPA"]
             and gmap["GROUPB"][HLX_NAME].size == facts["hlx_sizes"]["GROUPB"])

        # 5. rebuild refusals (keep-identical entries + hashlistex)
        rc, _o, _e = run("rebuild_pkg.py", "--pkg", pkg,
                         "--out", os.path.join(tmp, "x1.pkg"),
                         "--mod", "bzImage=" + modfile, "--quiet")
        step("refuses bzImage modification", rc != 0)
        rc, _o, _e = run("rebuild_pkg.py", "--pkg", pkg,
                         "--out", os.path.join(tmp, "x2.pkg"),
                         "--mod", "fake.sign=" + modfile, "--quiet")
        step("refuses .sign modification", rc != 0)
        rc, _o, _e = run("rebuild_pkg.py", "--pkg", pkg,
                         "--out", os.path.join(tmp, "x3.pkg"),
                         "--mod", HLX_NAME + "=" + modfile, "--quiet")
        step("refuses HASHLISTEX modification", rc != 0)
        rc, _o, _e = run("rebuild_pkg.py", "--pkg", pkg,
                         "--out", os.path.join(tmp, "x4.pkg"),
                         "--mod", "nope.bin=" + modfile, "--quiet")
        step("refuses unknown entry name", rc != 0)

        # 6. no-op rebuild stays valid (layout idempotence)
        rebuilt2 = os.path.join(tmp, "rebuilt2.pkg")
        rc, _o, err = run("rebuild_pkg.py", "--pkg", pkg, "--out", rebuilt2,
                          "--quiet")
        step("no-op rebuild exits 0", rc == 0, err.strip()[:120])
        step("no-op rebuild size identical",
             os.path.getsize(rebuilt2) == os.path.getsize(pkg))
        rc, out, _e = run("verify_pkg.py", "--pkg", rebuilt2, "--crc", "--quiet")
        step("no-op rebuild verifies PASS", rc == 0, out.strip()[-160:])

        # 7. --version rewrite (in-place counted-string, header size unchanged)
        ver = "TG7CMM140-680"
        with open(pkg, "rb") as f:
            hdr_o = f.read(facts["header_size"])
        _hso, groups_o = parse_header_region(hdr_o)
        orig_vers = {g.name: g.version for g in groups_o}
        layout_o = {(g.name, e.name): (e.size, e.offset)
                    for g in groups_o for e in g.entries}

        rebuilt3 = os.path.join(tmp, "rebuilt3.pkg")
        rc, out, err = run("rebuild_pkg.py", "--pkg", pkg, "--out", rebuilt3,
                           "--version", ver, "--quiet")
        step("rebuild --version exits 0", rc == 0, err.strip()[:120])
        step("--version keeps output size identical (header size preserved)",
             os.path.getsize(rebuilt3) == os.path.getsize(pkg),
             "%d vs %d" % (os.path.getsize(rebuilt3), os.path.getsize(pkg)))
        with open(rebuilt3, "rb") as f:
            hdr3 = f.read(facts["header_size"])
        _hs3, groups3 = parse_header_region(hdr3)
        step("all groups now %r" % ver,
             [g.version for g in groups3] == [ver] * len(groups3),
             str([g.version for g in groups3]))
        layout_v = {(g.name, e.name): (e.size, e.offset)
                    for g in groups3 for e in g.entries}
        step("--version leaves entry layout untouched", layout_o == layout_v)
        rc, out, _e = run("verify_pkg.py", "--pkg", rebuilt3, "--crc", "--quiet")
        step("--version rebuild verifies PASS", rc == 0, out.strip()[-160:])

        # --version combined with --mod (both apply)
        rebuilt4 = os.path.join(tmp, "rebuilt4.pkg")
        rc, _o, err = run("rebuild_pkg.py", "--pkg", pkg, "--out", rebuilt4,
                          "--mod", "beta.bin=" + modfile, "--version", ver,
                          "--quiet")
        step("rebuild --version + --mod exits 0", rc == 0, err.strip()[:120])
        with open(rebuilt4, "rb") as f:
            hdr4 = f.read(facts["header_size"])
        _hs4, groups4 = parse_header_region(hdr4)
        step("--version + --mod: versions set",
             [g.version for g in groups4] == [ver] * len(groups4))
        step("--version + --mod: beta still grew to 260",
             [e for g in groups4 if g.name == "GROUPA" for e in g.entries
              if e.name == "beta.bin"][0].size == 260)

        # --group restricts --version to a single group
        rebuilt5 = os.path.join(tmp, "rebuilt5.pkg")
        rc, _o, err = run("rebuild_pkg.py", "--pkg", pkg, "--out", rebuilt5,
                          "--group", "GROUPB", "--version", ver, "--quiet")
        step("rebuild --group --version exits 0", rc == 0, err.strip()[:120])
        with open(rebuilt5, "rb") as f:
            hdr5 = f.read(facts["header_size"])
        _hs5, groups5 = parse_header_region(hdr5)
        vmap = {g.name: g.version for g in groups5}
        step("--group sets only GROUPB, others keep original",
             vmap == {"GROUPA": orig_vers["GROUPA"], "GROUPB": ver,
                      "GROUPC": orig_vers["GROUPC"]}, str(vmap))

        # refusals: version longer than the 32-byte cap; --group matching nothing
        rc, _o, err = run("rebuild_pkg.py", "--pkg", pkg,
                          "--out", os.path.join(tmp, "x5.pkg"),
                          "--version", "X" * 33, "--quiet")
        step("refuses --version longer than 32 bytes", rc != 0, err.strip()[:120])
        rc, _o, err = run("rebuild_pkg.py", "--pkg", pkg,
                          "--out", os.path.join(tmp, "x6.pkg"),
                          "--group", "NOPE", "--version", ver, "--quiet")
        step("refuses --group matching no group (with --version)", rc != 0)

        # 8. negative gate controls
        rc, out, _e = run("neg_test_gates.py")
        step("neg_test_gates all cases", rc == 0,
             out.strip().splitlines()[-1] if out.strip() else "")
    finally:
        import shutil
        shutil.rmtree(tmp, ignore_errors=True)

    failed = sum(1 for _n, ok, _d in RESULTS if not ok)
    print("=== %d ok, %d failures ===" % (len(RESULTS) - failed, failed))
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()