// Application config of the installer view — mirrors EngineDataApplicationConfig.
// applicationName = modeID => the Director loads "VIEW_MODE_APPDOOR.swf" by convention.
package database.layer {

    import database.scene.AppdoorSceneDatabase;
    import database.transition.AppdoorTransitionDatabase;
    import framework.layer.BaseApplicationConfig;
    import resource.allWords.VIEW_MODE_APPDOOR.AppdoorAllWords;
    import resource.design.VIEW_MODE_APPDOOR.AppdoorAssets;

    public class AppdoorApplicationConfig extends BaseApplicationConfig {

        private static var mySelf:AppdoorApplicationConfig = null;

        public function AppdoorApplicationConfig(param1:AppdoorSingletonEnforcer) {
            super();
            if (param1 == null) {
                throw new Error("Direct caller of the constructer is prohibited");
            }
        }

        public static function getInstance():AppdoorApplicationConfig {
            if (mySelf == null) {
                mySelf = new AppdoorApplicationConfig(new AppdoorSingletonEnforcer());
            }
            return mySelf;
        }

        override public function get applicationName():String {
            return "VIEW_MODE_APPDOOR";
        }

        override public function get sceneDatabaseClass():Class {
            return AppdoorSceneDatabase;
        }

        override public function get transitionDatabaseClass():Class {
            return AppdoorTransitionDatabase;
        }

        override public function get assetsClass():Class {
            return AppdoorAssets;
        }

        override public function get useDefaultTheme():Boolean {
            return true;
        }

        override public function get allWordsClass():Class {
            return AppdoorAllWords;
        }

        override public function get defaultLayerLevel():int {
            return 1;
        }

        override public function get nativeWidth():Number {
            return 800;
        }

        override public function get nativeHeight():Number {
            return 480;
        }

        override public function get relationDirector():Boolean {
            return true;
        }

        override public function get autoBeepPlay():Boolean {
            return true;
        }
    }
}

// Uniquely named enforcer (must not collide with the factory one / director_fw.swc).
class AppdoorSingletonEnforcer {

    public function AppdoorSingletonEnforcer() {
        super();
    }
}
