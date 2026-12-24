// The installer's AllWords (i18n). Registers one XML (XLIFF) per locale; variants of the
// same language share a file. The XML files are deployed to
// hmi_contents/resource/allWords/Appdoor/ (source: apps/appdoor/allwords/).
package resource.allWords.VIEW_MODE_APPDOOR {

    import framework.resource.AllWordsManager;
    import framework.resource.IAllWordsCreator;

    public class AppdoorAllWords implements IAllWordsCreator {

        private static const DIR:String = "resource/allWords/Appdoor/20FHI_Allwords_Appdoor_";

        // locale (SystemLanguage.langCodeIdArray) -> language of the file
        private static const FILES:Array = [
            ["us-en", "English"], ["au-en", "English"], ["gb-en", "English"], ["jp-en", "English"],
            ["us-fr", "French"], ["fr-fr", "French"],
            ["es-es", "Spanish"], ["us-es", "Spanish"],
            ["de-de", "German"], ["nl-nl", "Dutch"], ["it-it", "Italian"], ["se-sv", "Swedish"],
            ["pl-pl", "Polish"], ["gr-el", "Greek"], ["cz-cs", "Czech"], ["ru-ru", "Russian"],
            ["pt-pt", "Portuguese"], ["no-no", "Norwegian"], ["dk-da", "Danish"], ["fi-fi", "Finnish"],
            ["ua-uk", "Ukrainian"], ["tr-tr", "Turkish"], ["hu-hu", "Hungarian"], ["sk-sk", "Slovak"],
            ["ro-ro", "Romanian"], ["sa-ar", "Arabic"], ["cn-zh", "Simplified_Chinese"],
            ["tw-zh", "Traditional_Chinese"], ["il-he", "Hebrew"], ["jp-ja", "Japanese"],
            ["jp-ko", "Korean"], ["my-ms", "Malay"], ["id-id", "Indonesian"], ["th-th", "Thai"],
            ["vn-vi", "Vietnamese"]
        ];

        private static var _allWords:AllWordsManager = null;

        public function AppdoorAllWords() {
            super();
        }

        public function get allWordsManager():AllWordsManager {
            return _allWords;
        }

        public function create(param1:String):void {
            if (param1 == null || param1 == "") {
                return;
            }
            if (_allWords == null) {
                _allWords = new AllWordsManager();
                for (var i:int = 0; i < FILES.length; i++) {
                    _allWords.addAllWordsFile(FILES[i][0], DIR + FILES[i][1] + ".xml", param1);
                }
            }
        }

        public function dispose():void {
            _allWords = null;
        }
    }
}
