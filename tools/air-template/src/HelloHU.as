// HelloHU.as — minimal AIR template for the GR86/BRZ HU (issue #42).
// No ANE, no services: toolchain test only (compiles and renders text).
// Build: bash build.sh   -> hello.swf (SWF v21, same format as the HU's VIEW_MODEs)
package {
    import flash.display.Sprite;
    import flash.text.TextField;
    import flash.events.Event;

    public class HelloHU extends Sprite {
        private var tf:TextField;
        private var frames:int = 0;
        public function HelloHU() {
            tf = new TextField();
            tf.width = 800; tf.height = 200;
            tf.x = 40; tf.y = 200;
            tf.text = "HU TEMPLATE OK";
            addChild(tf);
            addEventListener(Event.ENTER_FRAME, tick);
        }
        private function tick(e:Event):void {
            frames++;
            tf.text = "HU TEMPLATE OK  frame " + frames;
        }
    }
}
