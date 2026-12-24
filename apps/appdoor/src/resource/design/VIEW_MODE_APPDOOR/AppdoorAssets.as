// Assets (design atlas) — empty (text/Quads-only view), but instantiated so that
// BaseScreen.assets is not null.
package resource.design.VIEW_MODE_APPDOOR {

    import starling.utils.AssetManager;
    import starling.utils.IAssetsCreator;

    public class AppdoorAssets implements IAssetsCreator {

        private static var _assets:AssetManager = null;

        public function AppdoorAssets() {
            super();
        }

        public function get assetManager():AssetManager {
            return _assets;
        }

        public function create():void {
            if (_assets == null) {
                _assets = new AssetManager();
            }
        }

        public function dispose():void {
            if (_assets != null) {
                _assets.dispose();
                _assets = null;
            }
        }
    }
}
