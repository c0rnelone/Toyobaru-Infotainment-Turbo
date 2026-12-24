// Presenter (robotlegs StarlingMediator) of INFOTAINMENT TURBO (appdoor installer).
// Wires the view (AppdoorView) to the file-based IPC (AppdoorIpc, same package):
//  - refresh (poll ~2 s): manifest.json (active) + staging/ (staged) -> list; SAFE_MODE -> banner.
//  - INSTALL -> consent (sha256 fingerprint) -> CONFIRM writes requests/<pkg>.approve
//    -> progress until the daemon commits (it appears in the manifest as active).
//  - OPEN -> launching the installed app (Q2 loadBytes+allowCodeImport), unverified in the VM.
// Binding of this in callbacks/closures: explicit capture of the instance (self) — timer
// callbacks and the onAction passed by the view are invoked as bare functions (no guaranteed this).
package presenter {

    import robotlegs.extensions.starlingViewMap.impl.StarlingMediator;
    import view.AppdoorView;
    import flash.utils.setInterval;
    import flash.utils.clearInterval;
    import flash.utils.setTimeout;
    import flash.utils.clearTimeout;

    public class AppdoorPresenter extends StarlingMediator {

        [Inject]
        public var _view:AppdoorView = null;

        private var _pollTimer:int = 0;
        private var _commitTimer:int = 0;
        private var _pendingPkg:String = "";   // pkg (staging dir) awaiting commit
        private var _pendingId:String = "";    // app id (manifest) to detect as active
        private var _active:Array = [];
        private var _staged:Array = [];
        private var _uninstallApp:Object = null;    // app shown in the uninstall dialog
        private var _pendingUninstall:Object = null; // consented uninstall, waiting for the daemon

        private static const RES_STALE_MS:Number = 120000; // older snapshot = daemon stopped

        public function AppdoorPresenter() {
            super();
        }

        override public function initialize():void {
            var self:AppdoorPresenter = this;
            _view.setTitle(_view.str("APD_TITLE"));
            _view.setOnAction(function (action:String, pkg:String):void {
                self.onAction(action, pkg);
            });
            refresh();
            _pollTimer = setInterval(function ():void {
                self.refresh();
            }, 2000);
        }

        override public function destroy():void {
            if (_pollTimer != 0) { clearInterval(_pollTimer); _pollTimer = 0; }
            if (_commitTimer != 0) { clearTimeout(_commitTimer); _commitTimer = 0; }
        }

        public function refresh():void {
            if (!AppdoorIpc.daemonPresent()) {
                _view.setStatus(_view.str("APD_FOOT_MISSING", AppdoorIpc.STORE));
                _view.setApps([]);
                _view.setSafeMode(false);
                _view.setResources(null);
                return;
            }
            // BEFORE reading the manifest: the daemon saves it before consuming the request,
            // so "request consumed + app still present" really means rejection.
            var unPending:Boolean = _pendingUninstall != null
                && AppdoorIpc.isUninstallPending(String(_pendingUninstall.pkg));
            _active = AppdoorIpc.readActive();
            _staged = AppdoorIpc.readStaged();
            _view.setApps(_active.concat(_staged));
            _view.setStatus(_view.str("APD_FOOT_CONNECTED", String(_active.length), String(_staged.length)));
            _view.setSafeMode(AppdoorIpc.hasSafeMode());
            var res:Object = AppdoorIpc.readResources();
            if (res != null && Math.abs(new Date().time - res.ts * 1000) > RES_STALE_MS) res = null;
            _view.setResources(res);
            // progress of a consented uninstall
            if (_pendingUninstall != null) {
                var cur:Object = findActive(String(_pendingUninstall.pkg));
                if (cur == null || cur.release != _pendingUninstall.release) {
                    _view.setProgressStatus(_view.str("APD_PROG_REMOVED"));
                    if (_commitTimer == 0) {
                        var u:AppdoorPresenter = this;
                        _commitTimer = setTimeout(function ():void {
                            u.finishProgress();
                        }, 1600);
                    }
                } else if (!unPending) {
                    _view.setProgressStatus(_view.str("APD_PROG_UNINST_FAIL"));
                } else {
                    _view.setProgressStatus(_view.str("APD_PROG_WAIT_UNINST"));
                }
            }
            // progress of a pending consent: has the daemon committed?
            if (_pendingPkg != "") {
                if (AppdoorIpc.isActiveId(_pendingId)) {
                    _view.setProgressStatus(_view.str("APD_PROG_COMMITTED"));
                    if (_commitTimer == 0) {
                        var s:AppdoorPresenter = this;
                        _commitTimer = setTimeout(function ():void {
                            s.finishProgress();
                        }, 1600);
                    }
                } else if (!AppdoorIpc.isStaged(_pendingPkg)) {
                    _view.setProgressStatus(_view.str("APD_PROG_REJECT"));
                } else {
                    _view.setProgressStatus(_view.str("APD_PROG_WAIT_COMMIT"));
                }
            }
        }

        public function onAction(action:String, pkg:String):void {
            if (action == "install") {
                var app:Object = findStaged(pkg);
                if (app != null) {
                    _view.showConsent(app);
                } else {
                    _view.setStatus(_view.str("APD_ERR_NOT_STAGED", pkg));
                }
            } else if (action == "consent-confirm") {
                var capp:Object = findStaged(pkg);
                if (capp == null) { _view.hideConsent(); return; }
                var ok:Boolean = AppdoorIpc.approve(pkg, String(capp.sha));
                _view.hideConsent();
                if (ok) {
                    _pendingPkg = pkg;
                    _pendingId = String(capp.name);
                    _view.showProgress(capp);
                    _view.setProgressStatus(_view.str("APD_PROG_WAIT_COMMIT"));
                } else {
                    _view.setStatus(_view.str("APD_ERR_WRITE", pkg));
                }
            } else if (action == "consent-cancel") {
                _view.hideConsent();
            } else if (action == "uninstall") {
                _uninstallApp = findActive(pkg);
                if (_uninstallApp != null) _view.showUninstall(_uninstallApp);
            } else if (action == "uninstall-confirm") {
                var target:Object = _uninstallApp;
                _uninstallApp = null;
                _view.hideUninstall();
                if (target == null) return;
                if (AppdoorIpc.requestUninstall(String(target.pkg), String(target.release))) {
                    _pendingUninstall = target;
                    _view.showUninstallProgress(target);
                    _view.setProgressStatus(_view.str("APD_PROG_WAIT_UNINST"));
                } else {
                    _view.setStatus(_view.str("APD_ERR_WRITE", String(target.pkg)));
                }
            } else if (action == "uninstall-cancel") {
                _uninstallApp = null;
                _view.hideUninstall();
            } else if (action == "progress-back") {
                finishProgress();
            } else if (action == "open") {
                // Launch installed app: Loader.loadBytes(entry, allowCodeImport=true) — Q2,
                // unverified in the VM (render gap + sandbox). Honest notice for now.
                _view.setStatus(_view.str("APD_OPEN_PENDING", pkg));
            }
        }

        public function finishProgress():void {
            _view.hideProgress();
            _pendingPkg = "";
            _pendingUninstall = null;
            if (_commitTimer != 0) { clearTimeout(_commitTimer); _commitTimer = 0; }
            refresh();
        }

        private function findActive(appId:String):Object {
            for (var i:int = 0; i < _active.length; i++) {
                if (_active[i].pkg == appId) return _active[i];
            }
            return null;
        }

        private function findStaged(pkg:String):Object {
            for (var i:int = 0; i < _staged.length; i++) {
                if (_staged[i].pkg == pkg) return _staged[i];
            }
            return null;
        }
    }
}