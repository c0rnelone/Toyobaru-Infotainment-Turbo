// View of the INFOTAINMENT TURBO installer (VIEW_MODE_APPDOOR) — multi-state.
// Pattern = EngineDataView: Starling Quads + TextField (no Shape/Graphics in the HU's fork).
// The fork's TextField: sizing ONLY via ctor (w,h,text,fontName,size,color); the .size prop does
// NOT exist (amxmlc 1125). States: list (interactive) + consent + progress + SAFE_MODE.
// Interaction (INSTALL/OPEN/CONFIRM/CANCEL/BACK buttons) fires _onAction(action,pkg),
// which the presenter wires up. File-based IPC = AppdoorIpc (see presenter/AppdoorIpc.as).
// Design space 800x480.
package view {

    import framework.screen.BaseScreen;
    import starling.display.Quad;
    import starling.display.Sprite;
    import starling.text.TextField;
    import starling.utils.HAlign;
    import starling.events.TouchEvent;
    import starling.events.Touch;
    import starling.events.TouchPhase;

    public class AppdoorView extends BaseScreen {

        private static const FONT:String = "Verdana";
        private static const CYAN:uint  = 0x00E5FF;
        private static const RED:uint   = 0xEB0A1E;
        private static const GREEN:uint = 0x00E676;
        private static const AMBER:uint = 0xFFC400;
        private static const WHITE:uint = 0xF2F4F8;
        private static const GRAY:uint  = 0x8A93A3;
        private static const DIM:uint   = 0x7A8291;
        private static const PANEL:uint = 0x10131A;
        private static const BORDER:uint= 0x3A3F4A;
        private static const ROW_BG:uint= 0x161B25;
        private static const DARK:uint  = 0x0C0E13;
        private static const OVERLAY:uint = 0x1A1E28;

        private var _titleTxt:TextField;
        private var _list:Sprite;
        private var _statusTxt:TextField;
        private var _rows:Array = [];
        private var _onAction:Function = null;

        // overlays
        private var _safeBanner:Sprite;
        private var _consent:Sprite;
        private var _consentName:TextField;
        private var _consentVer:TextField;
        private var _consentSha:TextField;
        private var _consentPkg:String = "";
        private var _progress:Sprite;
        private var _progressName:TextField;
        private var _progressStatus:TextField;
        private var _progressTitle:TextField;
        private var _uninstall:Sprite;
        private var _uninstallName:TextField;
        private var _uninstallVer:TextField;

        // resources panel
        private var _resRam:TextField;
        private var _resCpu:TextField;
        private var _resDisk:TextField;

        public function AppdoorView() {
            super();
        }

        override public function create():void {
            addQ(0, 0, 800, 480, DARK);
            // title bar
            addQ(0, 0, 800, 40, PANEL);
            _titleTxt = addL(str("APD_TITLE"), 20, 9, 19, WHITE);
            addQ(20, 34, 205, 3, RED);
            addL(str("APD_SUBTITLE"), 540, 14, 11, GRAY);
            // list header
            addL(str("APD_COL_APP"), 24, 50, 10, GRAY);
            addL(str("APD_COL_STATUS"), 410, 50, 10, GRAY);
            addL(str("APD_COL_ACTION"), 544, 50, 10, GRAY);
            addQ(20, 64, 760, 2, BORDER);
            // row container
            _list = new Sprite();
            _list.x = 0;
            _list.y = 70;
            addChild(_list);
            // system resources (strip below the 5 visible rows, above the footer)
            addQ(20, 404, 760, 34, PANEL);
            _resRam = addL("", 32, 412, 11, GRAY);
            _resCpu = addL("", 360, 412, 11, GRAY);
            _resDisk = addL("", 470, 412, 11, GRAY);
            setResources(null);
            // footer
            addQ(0, 442, 800, 38, PANEL);
            _statusTxt = addL(str("APD_FOOT_INIT"), 200, 452, 11, DIM);
            _statusTxt.hAlign = HAlign.CENTER; // centered in the panel: (800 - 400) / 2 = 200
            addL("v0.1", 740, 452, 10, DIM);
            // overlays (on top, hidden)
            buildSafeBanner();
            buildConsent();
            buildUninstall();
            buildProgress();
            _initializeStatus = true;
        }

        // ---------- texts (AllWords) ----------
        // Same pattern as the factory views: ScreenFactory injects allWords (BaseScreen)
        // before create(). {0}/{1} are replaced by the arguments. Missing key => "".
        public function str(key:String, arg0:String = null, arg1:String = null):String {
            var s:String = (allWords != null) ? allWords.getString(key) : null;
            if (s == null) return "";
            if (arg0 != null) s = s.split("{0}").join(arg0);
            if (arg1 != null) s = s.split("{1}").join(arg1);
            return s;
        }

        // Only translates what is drawn; the logic still compares the untranslated status.
        private function statusText(status:String):String {
            if (status == "ACTIVE") return str("APD_ST_ACTIVE");
            if (status == "STAGED") return str("APD_ST_STAGED");
            return status;
        }

        // ---------- drawing helpers ----------
        private function addQ(x:Number, y:Number, w:Number, h:Number, color:uint, alpha:Number = 1):Quad {
            var q:Quad = new Quad(w, h, color);
            q.alpha = alpha; q.x = x; q.y = y;
            addChild(q);
            return q;
        }

        private function addL(t:String, x:Number, y:Number, size:int, color:uint):TextField {
            var tf:TextField = new TextField(400, size + 12, t, FONT, size, color);
            tf.hAlign = HAlign.LEFT; // the ctor's default is CENTER (x would stop being the left edge)
            tf.x = x;
            tf.y = y;
            addChild(tf);
            return tf;
        }

        private function mkLabel(t:String, x:int, y:int, size:int, color:uint):TextField {
            var tf:TextField = new TextField(400, size + 12, t, FONT, size, color);
            tf.hAlign = HAlign.LEFT;
            tf.x = x;
            tf.y = y;
            return tf;
        }

        private function mkQuad(x:int, y:int, w:int, h:int, color:uint):Quad {
            var q:Quad = new Quad(w, h, color);
            q.x = x; q.y = y;
            return q;
        }

        // Interactive button: background quad (touchable) + centered label (not touchable).
        // The closure captures action/pkg as parameters (per-call capture, not by loop variable).
        private function mkButton(parent:Sprite, x:int, y:int, w:int, h:int, label:String,
                                  color:uint, txtColor:uint, action:String, pkg:String):void {
            var bg:Quad = new Quad(w, h, color);
            bg.x = x; bg.y = y;
            bg.touchable = true;
            parent.addChild(bg);
            var bt:TextField = new TextField(w, 22, label, FONT, 12, txtColor);
            bt.x = x; // field of width w with hAlign CENTER: already centers the text
            bt.y = y + (h - 22) / 2;
            bt.touchable = false;
            parent.addChild(bt);
            bg.addEventListener(TouchEvent.TOUCH, function (e:TouchEvent):void {
                var t:Touch = e.getTouch(bg);
                if (t != null && t.phase == TouchPhase.ENDED && _onAction != null) _onAction(action, pkg);
            });
        }

        // Button whose pkg is resolved ON TAP (_consentPkg), not at build time: the closure of
        // mkButton would capture the String by value (empty) instead of the current package.
        private function mkButtonDyn(parent:Sprite, x:int, y:int, w:int, h:int, label:String,
                                     color:uint, txtColor:uint, action:String):void {
            var bg:Quad = new Quad(w, h, color);
            bg.x = x; bg.y = y; bg.touchable = true;
            parent.addChild(bg);
            var bt:TextField = new TextField(w, 22, label, FONT, 12, txtColor);
            bt.x = x; // field of width w with hAlign CENTER: already centers the text
            bt.y = y + (h - 22) / 2;
            bt.touchable = false;
            parent.addChild(bt);
            bg.addEventListener(TouchEvent.TOUCH, function (e:TouchEvent):void {
                var t:Touch = e.getTouch(bg);
                if (t != null && t.phase == TouchPhase.ENDED && _onAction != null) _onAction(action, _consentPkg);
            });
        }

        // ---------- presenter API ----------
        public function setOnAction(fn:Function):void {
            _onAction = fn;
        }

        public function setTitle(s:String):void {
            _titleTxt.text = s;
        }

        public function setStatus(s:String):void {
            _statusTxt.text = s;
        }

        public function setApps(apps:Array):void {
            for (var r:int = 0; r < _rows.length; r++) {
                _list.removeChild(_rows[r]);
                _rows[r].dispose();
            }
            _rows = [];
            var y:int = 0;
            for (var i:int = 0; i < apps.length; i++) {
                var a:Object = apps[i];
                var rowH:int = 66;
                var row:Sprite = new Sprite();
                row.x = 0; row.y = y;
                _list.addChild(row);
                row.addChild(mkQuad(20, 0, 760, rowH - 6, ROW_BG));
                row.addChild(mkLabel(String(a.name), 34, 8, 16, WHITE));
                row.addChild(mkLabel(String(a.pkg), 34, 34, 10, GRAY));
                row.addChild(mkLabel("v" + String(a.version), 320, 22, 12, GRAY));
                var stColor:uint = (a.status == "ACTIVE") ? GREEN : ((a.status == "STAGED") ? AMBER : DIM);
                row.addChild(mkLabel(statusText(String(a.status)), 410, 22, 12, stColor));
                var active:Boolean = (a.status == "ACTIVE");
                if (active) {
                    mkButton(row, 544, 14, 124, 32, str("APD_BTN_UNINSTALL"), RED, WHITE, "uninstall", String(a.pkg));
                }
                mkButton(row, 676, 14, 92, 32, active ? str("APD_BTN_OPEN") : str("APD_BTN_INSTALL"),
                         active ? CYAN : GREEN, DARK, active ? "open" : "install", String(a.pkg));
                _rows.push(row);
                y += rowH;
            }
        }

        public function setSafeMode(on:Boolean):void {
            _safeBanner.visible = on;
        }

        // ---------- consent ----------
        private function buildConsent():void {
            _consent = new Sprite();
            _consent.visible = false;
            // modal background (touchable, to block the list underneath)
            var scrim:Quad = new Quad(800, 480, 0x000000);
            scrim.alpha = 0.6; scrim.touchable = true;
            _consent.addChild(scrim);
            var px:int = 80, py:int = 90, pw:int = 640, ph:int = 300;
            _consent.addChild(mkQuad(px - 2, py - 2, pw + 4, ph + 4, BORDER));
            _consent.addChild(mkQuad(px, py, pw, ph, OVERLAY));
            _consent.addChild(mkLabel(str("APD_CONSENT_TITLE"),px + 24, py + 18, 16, WHITE));
            _consent.addChild(mkQuad(px + 24, py + 44, 180, 3, RED));
            _consentName = mkLabel("", px + 24, py + 60, 20, WHITE);
            _consent.addChild(_consentName);
            _consentVer = mkLabel("", px + 24, py + 96, 12, GRAY);
            _consent.addChild(_consentVer);
            var org:TextField = mkLabel(str("APD_CONSENT_SOURCE"), px + 24, py + 118, 11, GRAY);
            _consent.addChild(org);
            _consent.addChild(mkLabel(str("APD_CONSENT_SHA"), px + 24, py + 150, 11, GRAY));
            _consentSha = mkLabel("", px + 24, py + 170, 13, CYAN);
            _consent.addChild(_consentSha);
            var warn:TextField = mkLabel(str("APD_CONSENT_WARN"), px + 24, py + 200, 10, DIM);
            _consent.addChild(warn);
            mkButtonDyn(_consent, px + 24, py + ph - 56, 150, 40, str("APD_BTN_CANCEL"), GRAY, DARK, "consent-cancel");
            mkButtonDyn(_consent, px + pw - 224, py + ph - 56, 200, 40, str("APD_BTN_CONFIRM"), GREEN, DARK, "consent-confirm");
            addChild(_consent);
        }

        public function showConsent(app:Object):void {
            _consentPkg = String(app.pkg);
            _consentName.text = String(app.name);
            _consentVer.text = str("APD_CONSENT_VERSION", String(app.version));
            var s:String = String(app.sha);
            _consentSha.text = (s.length > 16) ? (s.substring(0, 16) + "…") : ((s.length > 0) ? s : "—");
            // the CONFIRM/CANCEL buttons carry the current pkg
            _consent.visible = true;
        }

        public function hideConsent():void {
            _consent.visible = false;
        }

        // ---------- uninstall confirmation ----------
        private function buildUninstall():void {
            _uninstall = new Sprite();
            _uninstall.visible = false;
            var scrim:Quad = new Quad(800, 480, 0x000000);
            scrim.alpha = 0.6; scrim.touchable = true;
            _uninstall.addChild(scrim);
            var px:int = 140, py:int = 120, pw:int = 520, ph:int = 240;
            _uninstall.addChild(mkQuad(px - 2, py - 2, pw + 4, ph + 4, BORDER));
            _uninstall.addChild(mkQuad(px, py, pw, ph, OVERLAY));
            _uninstall.addChild(mkLabel(str("APD_UNINST_TITLE"), px + 24, py + 18, 16, WHITE));
            _uninstall.addChild(mkQuad(px + 24, py + 44, 180, 3, RED));
            _uninstallName = mkLabel("", px + 24, py + 60, 20, WHITE);
            _uninstall.addChild(_uninstallName);
            _uninstallVer = mkLabel("", px + 24, py + 96, 12, GRAY);
            _uninstall.addChild(_uninstallVer);
            _uninstall.addChild(mkLabel(str("APD_UNINST_WARN"), px + 24, py + 130, 11, AMBER));
            mkButton(_uninstall, px + 24, py + ph - 56, 150, 40, str("APD_BTN_CANCEL"), GRAY, DARK, "uninstall-cancel", "");
            mkButton(_uninstall, px + pw - 224, py + ph - 56, 200, 40, str("APD_BTN_UNINSTALL"), RED, WHITE, "uninstall-confirm", "");
            addChild(_uninstall);
        }

        public function showUninstall(app:Object):void {
            _uninstallName.text = String(app.name);
            _uninstallVer.text = str("APD_CONSENT_VERSION", String(app.version));
            _uninstall.visible = true;
        }

        public function hideUninstall():void {
            _uninstall.visible = false;
        }

        // ---------- resources ----------
        // res = AppdoorIpc.readResources() or null (no snapshot or stale).
        public function setResources(res:Object):void {
            if (res == null) {
                _resRam.text = str("APD_RES_NA");
                _resCpu.text = "";
                _resDisk.text = "";
                return;
            }
            _resRam.text = (res.memTotalKb >= 0 && res.memAvailKb >= 0)
                ? str("APD_RES_RAM", mb(res.memTotalKb - res.memAvailKb), mb(res.memAvailKb)) : "";
            _resCpu.text = (res.cpuPct >= 0) ? str("APD_RES_CPU", String(res.cpuPct)) : "";
            _resDisk.text = (res.diskUsedKb >= 0 && res.diskFreeKb >= 0)
                ? str("APD_RES_DISK", mb(res.diskUsedKb), mb(res.diskFreeKb)) : "";
        }

        private function mb(kb:Number):String {
            return String(Math.round(kb / 1024));
        }

        // ---------- progress ----------
        private function buildProgress():void {
            _progress = new Sprite();
            _progress.visible = false;
            var scrim:Quad = new Quad(800, 480, 0x000000);
            scrim.alpha = 0.6; scrim.touchable = true;
            _progress.addChild(scrim);
            var px:int = 140, py:int = 150, pw:int = 520, ph:int = 180;
            _progress.addChild(mkQuad(px - 2, py - 2, pw + 4, ph + 4, BORDER));
            _progress.addChild(mkQuad(px, py, pw, ph, OVERLAY));
            _progressTitle = mkLabel("", px + 24, py + 18, 16, WHITE);
            _progress.addChild(_progressTitle);
            _progressName = mkLabel("", px + 24, py + 52, 18, WHITE);
            _progress.addChild(_progressName);
            _progressStatus = mkLabel("", px + 24, py + 88, 12, AMBER);
            _progress.addChild(_progressStatus);
            mkButton(_progress, px + pw - 154, py + ph - 52, 130, 36, str("APD_BTN_BACK"),GRAY, DARK, "progress-back", "");
            addChild(_progress);
        }

        public function showUninstallProgress(app:Object):void {
            showProgress(app);
            _progressTitle.text = str("APD_PROG_UNINST_TITLE");
        }

        public function showProgress(app:Object):void {
            _progressTitle.text = str("APD_PROG_TITLE");
            _progressName.text = String(app.name) + "  v" + String(app.version);
            _progressStatus.text = str("APD_PROG_WAITING");
            _progress.visible = true;
        }

        public function setProgressStatus(s:String):void {
            _progressStatus.text = s;
        }

        public function hideProgress():void {
            _progress.visible = false;
        }

        // ---------- SAFE_MODE banner ----------
        private function buildSafeBanner():void {
            _safeBanner = new Sprite();
            _safeBanner.visible = false;
            _safeBanner.addChild(mkQuad(0, 40, 800, 30, RED));
            _safeBanner.addChild(mkLabel(str("APD_SAFE_MODE"),20, 47, 13, WHITE));
            addChild(_safeBanner);
        }

        override public function destroy():void {
        }

        override public function show():void {
        }

        override public function hide():void {
        }

        override public function stateUpdate(param1:String):void {
        }
    }
}