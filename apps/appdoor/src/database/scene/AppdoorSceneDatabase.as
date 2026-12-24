// Scene registry — mirrors EngineDataSceneDatabase.
// The outer key matches the modeID (applicationName) and the TransitionDatabase's targetScene.
package database.scene {

    import framework.scene.BaseSceneDatabase;
    import view.AppdoorView;

    public class AppdoorSceneDatabase extends BaseSceneDatabase {

        public static const data:Object = {"VIEW_MODE_APPDOOR":{
            "DEFAULT":"APPDOOR001ViewScene",
            "APPDOOR001ViewScene":[{
                "screenClass":AppdoorView,
                "layerLevel":0
            }]
        }};

        public function AppdoorSceneDatabase() {
            super();
        }

        override protected function get SCENE_LIST():Object {
            return data;
        }
    }
}
