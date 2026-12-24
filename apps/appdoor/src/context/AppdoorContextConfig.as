// Mediator mapping (robotlegs) — mirrors EngineDataContextConfig.
package context {

    import presenter.AppdoorPresenter;
    import robotlegs.bender.extensions.mediatorMap.api.IMediatorMap;
    import robotlegs.bender.framework.api.IConfig;
    import view.AppdoorView;

    public class AppdoorContextConfig implements IConfig {

        [Inject]
        public var mediatorMap:IMediatorMap;

        public function AppdoorContextConfig() {
            super();
        }

        public function configure():void {
            mediatorMap.map(AppdoorView).namespace1::toMediator(AppdoorPresenter);
        }
    }
}
namespace namespace1 = "robotlegs.bender.extensions.mediatorMap.dsl:IMediatorMapper";
