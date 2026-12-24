// Transition registry — mirrors EngineDataTransitionDatabase.
// actionType "Start" (scoped to this application) => SceneTransitionFacade.defaultTransition() launches the view.
package database.transition {

    import framework.transition.BaseTransitionDatabase;

    public class AppdoorTransitionDatabase extends BaseTransitionDatabase {

        private static const data:Array = [{
            "currentScene":"Global",
            "actionType":"Start",
            "validationClasses":[],
            "targetScene":"VIEW_MODE_APPDOOR",
            "animationClass":null
        }];

        public function AppdoorTransitionDatabase() {
            super();
        }

        override protected function get TRANSITION_LIST():Array {
            return data;
        }
    }
}
