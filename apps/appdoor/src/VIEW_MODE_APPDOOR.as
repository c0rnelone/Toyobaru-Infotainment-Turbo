// VIEW_MODE_APPDOOR — entry point of the installer view (app door).
// 1:1 mirror of the VIEW_MODE_ENGINEDATA pattern (BaseApplication + config + context).
// The Director loads this SWF by naming convention (URLRequest("VIEW_MODE_APPDOOR.swf")).
package {

    import context.AppdoorContextConfig;
    import database.layer.AppdoorApplicationConfig;
    import director.ActiveContentsMonitorEvent;
    import feathers.themes.BasicTheme;
    import framework.systemLanguage.SystemLanguage;
    import framework.transition.SceneTransitionFacade;
    import launcher.BaseApplication;

    [SWF(width="800",height="480",backgroundColor="#000000",frameRate="60")]
    public class VIEW_MODE_APPDOOR extends BaseApplication {

        public function VIEW_MODE_APPDOOR() {
            super(AppdoorApplicationConfig.getInstance(), AppdoorContextConfig);
            trace("APPDOOR-TRACE: doc-ctor");
        }

        override protected function launcherStartTransition(param1:ActiveContentsMonitorEvent):void {
            trace("APPDOOR-TRACE: startTransition");
            sceneTransitionFacade.historyClear();
            sceneTransitionFacade.defaultTransition();
        }

        override protected function launcherStopTransition(param1:ActiveContentsMonitorEvent):void {
            sceneTransitionFacade.hide();
        }

        override protected function refreshStartTransition():void {
            var _loc1_:* = activeContentsMonitor.optionInfo;
        }

        override public function finalize():void {
            super.finalize();
        }

        override protected function standAloneStartTransition():void {
            sceneTransitionFacade.defaultTransition();
        }

        override protected function standAlonePrepare():void {
            SceneTransitionFacade.defaultTheme = BasicTheme;
        }

        override protected function setDefaultSystemLanguageOnStandAlone():void {
            SystemLanguage.defaultLanguage = "us-en";
        }
    }
}
