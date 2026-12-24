// FILE-based IPC with the appdoor daemon (store /data/apps).
// The daemon has NO HTTP server: consent is written as a file,
// requests/<pkg>.approve, whose body is the install_sha (sha256 of install.json);
// the daemon compares it with the one in the meta and, if it matches, commits (sha256 binding).
// State: manifest.json (committed/active apps) + staging/<pkg>/.appdoor-meta
// (packages awaiting consent). SAFE_MODE = state/SAFE_MODE.
// Ground truth verified by running the daemon on the host (2026-12-22).
package presenter {

    import flash.filesystem.File;
    import flash.filesystem.FileStream;
    import flash.filesystem.FileMode;
    import flash.utils.ByteArray;

    public class AppdoorIpc {

        public static const STORE:String = "/data/apps";

        // is the daemon store present? (if not, the HMI shows "daemon: not connected")
        public static function daemonPresent():Boolean {
            var f:File = new File(STORE);
            return f.exists && f.isDirectory;
        }

        // Committed (ACTIVE) apps from manifest.json. The manifest has NO name -> the id is shown.
        public static function readActive():Array {
            var out:Array = [];
            var f:File = new File(STORE + "/manifest.json");
            if (!f.exists) return out;
            try {
                var arr:Array = parseManifestApps(readText(f));
                for (var i:int = 0; i < arr.length; i++) out.push(arr[i]);
            } catch (e:Error) {
                trace("APPDOOR-IPC: readActive " + e.message);
            }
            return out;
        }

        // Packages awaiting consent, from staging/<pkg>/.appdoor-meta.
        public static function readStaged():Array {
            var out:Array = [];
            var stg:File = new File(STORE + "/staging");
            if (!stg.exists || !stg.isDirectory) return out;
            var dirs:Array = stg.getDirectoryListing();
            for (var i:int = 0; i < dirs.length; i++) {
                var dir:File = dirs[i];
                if (!dir.isDirectory) continue;
                if (dir.name.charAt(0) == ".") continue;
                var meta:File = dir.resolvePath(".appdoor-meta");
                if (!meta.exists) continue;
                try {
                    var kv:Object = parseMeta(readText(meta));
                    out.push({
                        pkg: dir.name,
                        name: (kv.id != null && kv.id != "") ? String(kv.id) : dir.name,
                        version: (kv.version != null) ? String(kv.version) : "?",
                        status: "STAGED",
                        sha: (kv.install_sha != null) ? String(kv.install_sha) : ""
                    });
                } catch (e2:Error) {
                    trace("APPDOOR-IPC: readStaged " + dir.name + " " + e2.message);
                }
            }
            return out;
        }

        // Consent: write install_sha to requests/<pkg>.approve (the daemon compares it + commits).
        public static function approve(pkg:String, installSha:String):Boolean {
            try {
                var req:File = new File(STORE + "/requests");
                var ap:File = req.resolvePath(pkg + ".approve");
                var fs:FileStream = new FileStream();
                fs.open(ap, FileMode.WRITE);
                fs.writeUTFBytes(installSha);
                fs.close();
                return true;
            } catch (e:Error) {
                trace("APPDOOR-IPC: approve " + pkg + " " + e.message);
                return false;
            }
        }

        // Uninstall consent: requests/<id>.uninstall with the release the user saw;
        // the daemon only removes it if that is still the active one. tmp + rename: never reads half a file.
        public static function requestUninstall(appId:String, release:String):Boolean {
            try {
                var req:File = new File(STORE + "/requests");
                var tmp:File = req.resolvePath(appId + ".uninstall.tmp");
                var fs:FileStream = new FileStream();
                fs.open(tmp, FileMode.WRITE);
                fs.writeUTFBytes(release);
                fs.close();
                tmp.moveTo(req.resolvePath(appId + ".uninstall"), true);
                return true;
            } catch (e:Error) {
                trace("APPDOOR-IPC: uninstall " + appId + " " + e.message);
                return false;
            }
        }

        // has the daemon not consumed the uninstall request yet?
        public static function isUninstallPending(appId:String):Boolean {
            return new File(STORE + "/requests/" + appId + ".uninstall").exists;
        }

        // Resources snapshot (state/resources.json) published by the daemon. null = not readable.
        // Each numeric field is -1 if missing.
        public static function readResources():Object {
            var f:File = new File(STORE + "/state/resources.json");
            if (!f.exists) return null;
            try {
                var txt:String = readText(f);
                return {
                    ts: jsonNum(txt, "ts"),
                    memTotalKb: jsonNum(txt, "mem_total_kb"),
                    memAvailKb: jsonNum(txt, "mem_available_kb"),
                    cpuPct: jsonNum(txt, "cpu_pct"),
                    diskUsedKb: jsonNum(txt, "disk_used_kb"),
                    diskFreeKb: jsonNum(txt, "disk_free_kb")
                };
            } catch (e:Error) {
                trace("APPDOOR-IPC: readResources " + e.message);
            }
            return null;
        }

        public static function hasSafeMode():Boolean {
            return new File(STORE + "/state/SAFE_MODE").exists;
        }

        // is the app id already committed (active)? — for consent progress.
        public static function isActiveId(appId:String):Boolean {
            var apps:Array = readActive();
            for (var i:int = 0; i < apps.length; i++) {
                if (apps[i].pkg == appId) return true;
            }
            return false;
        }

        // is the package still in staging? (not committed yet)
        public static function isStaged(pkg:String):Boolean {
            var f:File = new File(STORE + "/staging/" + pkg);
            return f.exists && f.isDirectory;
        }

        // ---------------- internals ----------------

        private static function readText(f:File):String {
            var fs:FileStream = new FileStream();
            fs.open(f, FileMode.READ);
            var bytes:ByteArray = new ByteArray();
            fs.readBytes(bytes, 0, f.size);
            fs.close();
            return bytes.readUTFBytes(bytes.length);
        }

        // .appdoor-meta = key=value lines (id/version/entry/entry_sha/install_sha).
        private static function parseMeta(txt:String):Object {
            var o:Object = {};
            var lines:Array = txt.split("\n");
            for (var i:int = 0; i < lines.length; i++) {
                var ln:String = lines[i];
                var eq:int = ln.indexOf("=");
                if (eq < 0) continue;
                var k:String = ln.substr(0, eq);
                var v:String = ln.substr(eq + 1);
                while (v.length > 0 && v.charAt(v.length - 1) == "\r") v = v.substring(0, v.length - 1);
                o[k] = v;
            }
            return o;
        }

        // Manual manifest parser (the daemon's fixed format; no dependency on air.JSON):
        // {"schema_version":1,"apps":[{...},{...}]}  ->  [{pkg,name,version,release,status,sha},...]
        private static function parseManifestApps(txt:String):Array {
            var out:Array = [];
            var ai:int = txt.indexOf("\"apps\"");
            if (ai < 0) return out;
            var br:int = txt.indexOf("[", ai);
            if (br < 0) return out;
            var depth:int = 0;
            var objStart:int = -1;
            for (var i:int = br; i < txt.length; i++) {
                var c:String = txt.charAt(i);
                if (c == "{") {
                    if (depth == 0) objStart = i;
                    depth++;
                } else if (c == "}") {
                    depth--;
                    if (depth == 0 && objStart >= 0) {
                        out.push(parseAppObj(txt.substring(objStart, i + 1)));
                        objStart = -1;
                    }
                } else if (c == "]" && depth == 0) {
                    break;
                }
            }
            return out;
        }

        private static function parseAppObj(objStr:String):Object {
            return {
                pkg: jsonStr(objStr, "id"),
                name: jsonStr(objStr, "id"),   // the manifest has no name -> the id is shown
                version: jsonStr(objStr, "version"),
                release: jsonStr(objStr, "release"),
                status: "ACTIVE",               // the manifest only contains committed apps
                sha: jsonStr(objStr, "entry_sha")
            };
        }

        private static function jsonNum(obj:String, key:String):Number {
            var k:String = "\"" + key + "\"";
            var ki:int = obj.indexOf(k);
            if (ki < 0) return -1;
            var ci:int = obj.indexOf(":", ki + k.length);
            if (ci < 0) return -1;
            var n:Number = parseFloat(obj.substr(ci + 1, 24));
            return isNaN(n) ? -1 : n;
        }

        private static function jsonStr(obj:String, key:String):String {
            var k:String = "\"" + key + "\"";
            var ki:int = obj.indexOf(k);
            if (ki < 0) return "";
            var ci:int = obj.indexOf(":", ki + k.length);
            if (ci < 0) return "";
            var qi:int = obj.indexOf("\"", ci + 1);
            if (qi < 0) return "";
            var qe:int = obj.indexOf("\"", qi + 1);
            if (qe < 0) return "";
            return obj.substring(qi + 1, qe);
        }
    }
}