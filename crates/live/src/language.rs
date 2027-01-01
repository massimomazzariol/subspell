//! Which language is spoken, told by the small words of the live model. TinyASR must know it, and the second model writes
//! nonsense in languages it does not know: Swedish came out as half Dutch, Czech as half Polish. See docs/EXPERIMENTS.md.
use crate::alphabet::{Alphabet, alphabet};

/// Newest words of the live model that tell TinyASR the language.
pub const WINDOW: usize = 10;
/// For the correction a mistake costs more: a sentence in a language it does not know is lost. So it looks at more words.
pub const LONG_WINDOW: usize = 15;
/// Back in a language it knows, it must not wait for all of them: so few are enough if they leave less doubt.
pub const BACK: usize = 6;
const SURE_BACK: f64 = 3.;
/// A small word counts 1, shared by the languages that have it. So much decides, and so many times the next language.
const SURE: f64 = 2.;
const CLEAR: f64 = 2.;
/// What a letter counts that only one of the languages has.
const LETTER: f64 = 0.5;

/// `pack`: file of TinyASR, where it was better than the live model. Without one the live model writes.
/// `corrected`: the second model knows it.
pub struct Language { pub code: &'static str, pub pack: &'static str, letters: &'static str, pub corrected: bool, words: &'static str }
/// Any language in letters that none of the others has.
const OTHER: &str = "other";
/// "sv" stands for Swedish, Danish and Norwegian: nothing here needs them apart.
pub const LANGUAGES: &[Language] = &[
    Language { code: "de", pack: "fr-de", letters: "ßü", corrected: true,
               words: "der die das und ist nicht ich ein zu wir auf mit auch sie den von es sich dem für hat sind aber wie noch dass eine einen einer du wenn oder haben wird werden bei nach aus nur wer mir mich dir dich ihr uns kann schon hier ja nein war im am so man was als" },
    Language { code: "en", pack: "", letters: "", corrected: true,
               words: "the and is of to you it that with for this are was were be have has not but they we he she his her at from by an or if what which there their can will would i do don't it's my your me so all one about just when who how out up no yes in on as" },
    Language { code: "fr", pack: "fr-de", letters: "œê", corrected: true,
               words: "le les et est pas je une que des vous dans qui il elle nous sur pour ce cette avec sont mais plus par au aux du ne se son sa ses leur été être on tu c'est ont fait tout comme ou si la de un en à y" },
    Language { code: "it", pack: "", letters: "ò", corrected: true,
               words: "il che di è non per sono della una con gli mi del dei delle nel nella alla al da più anche come ma se questo questa si lo ha hanno suo sua loro stato essere ci io tu perché quando i le la un e a in ho dal dalla nei" },
    Language { code: "es", pack: "", letters: "ñ", corrected: true,
               words: "el los y es que por con las una del se lo para como más pero su sus al este esta son fue ha han muy yo tú está ser también cuando sin sobre entre hay porque la de en un no a le les me" },
    Language { code: "pt", pack: "", letters: "ãõ", corrected: true,
               words: "o os não que um uma do da com em se é dos das no na nos nas por para mais mas como seu sua ao foi são ser está também eu você muito quando isso ele ela pelo pela de e a as" },
    Language { code: "nl", pack: "", letters: "", corrected: true,
               words: "de het een en niet ik van dat voor op zijn maar met is te die er aan ook als bij naar om wat dit deze worden werd wordt je hij ze we was heeft hebben kan uit nog geen in of over" },
    Language { code: "pl", pack: "pl-cs-sk", letters: "łąęśżź", corrected: true,
               words: "i w nie na się że to jest z do jak co po jego dla ale przez od był była są tym tego która który które ich być jako może tylko o za a czy tak już ja ty my przy" },
    Language { code: "vi", pack: "", letters: "ơưđ", corrected: true,
               words: "là và của không có một người cho được này tôi trong các những với để từ đã khi như nhưng" },
    Language { code: "tr", pack: "tr-az", letters: "ığş", corrected: false,
               words: "bir ve bu için ile de da çok ne var daha gibi olarak olan ama en ben sen o kadar sonra değil her mi mı onun ise iki ya" },
    Language { code: "sv", pack: "", letters: "åø", corrected: false,
               words: "och att det är en som på för med av den inte har till ett om var han hon de jag vi men från så kan i og at er af ikke til hun jeg fra der sig seg være blev ble eller også efter etter når skal vil denne dette mange ved man mycket under vara sina alla sig mot inte mellan andra sin sitt bara skulle kunna flera noen andre kunne mellem mellom meget" },
    Language { code: "cs", pack: "pl-cs-sk", letters: "ěřů", corrected: false,
               words: "je se na že to v s z do jsem jsou ale jak jako by ne pro za po ze jeho který která které nebo když tak také už může byl byla bylo být co si i a o k ve při podle mezi aby jejich" },
    Language { code: "sk", pack: "pl-cs-sk", letters: "ľĺŕ", corrected: false,
               words: "je sa na že to v s z do som sú ale ako by nie pre za po zo jeho ktorý ktorá ktoré alebo keď tak tiež už môže bol bola bolo byť čo si i a o k vo pri podľa medzi aby ich" },
    Language { code: "hr", pack: "", letters: "", corrected: false,
               words: "je se na da su u i za od koji koja koje kao ali nije bio bila bilo biti što ne iz sam smo po s ili to te kako više će može samo već ima prema jer ako nakon jedan između ih nego kada gdje bez samo sve svi" },
    Language { code: "ro", pack: "", letters: "șță", corrected: false,
               words: "și în nu să cu pe care este la din pentru mai sunt o un ca au fost dar ce lui de a se ale al unei unui sau fi acest această prin" },
    Language { code: "hu", pack: "", letters: "őű", corrected: false,
               words: "a az és hogy nem is egy van volt ez de meg ha mint csak már azt el még mert vagy ki lesz voltak amely akik ezt ami minden után között" },
    Language { code: "fi", pack: "", letters: "", corrected: false,
               words: "ja on ei se että oli mutta kun ovat hän niin myös joka ole sen tai kuin mitä tämä voi minä sinä he me ne jotka olla ollut vain jos sitä hänen kanssa" },
    Language { code: "et", pack: "", letters: "", corrected: false,
               words: "ja on ei see et oli aga kui ka mis kes ta nad oma või seda selle mida ning siis veel olid pole nii üks kuid mille nende sest pärast enam võib väga kus koos tema neid kõik mitte juba ainult kuna ära pidi sai saab peab mõned teised" },
    Language { code: "ru", pack: "en-ru-uk", letters: "ыэё", corrected: false,
               words: "и в не на что он с как это по но из у за к от же так вы бы мы я все её его только было быть для или они до если когда есть то также был была были их чтобы может которые который да нет" },
    Language { code: "uk", pack: "en-ru-uk", letters: "іїєґ", corrected: false,
               words: "і в на що не з та це як до у за по від він але для вони ми я ви його її які який яка чи або так може був була було бути також коли із щоб ще" },
    Language { code: "bg", pack: "", letters: "ъ", corrected: false,
               words: "и в на да се не за от е са с по че като но или това които който която беше ще до си има може при след още много" },
    Language { code: OTHER, pack: "", letters: "", corrected: true, words: "" },
];

pub fn bare(word: &str) -> String { word.to_lowercase().chars().filter(|c| c.is_alphanumeric()).collect() }

/// For which languages this word speaks, and how much.
pub fn votes(word: &str) -> Vec<(usize, f64)> {
    if !matches!(alphabet(word), None | Some(Alphabet::Latin | Alphabet::CYRILLIC)) {
        return LANGUAGES.iter().position(|l| l.code == OTHER).map(|l| (l, 1.)).into_iter().collect();
    }
    let known: Vec<usize> = (0..LANGUAGES.len()).filter(|&l| LANGUAGES[l].words.split(' ').any(|w| w == word)).collect();
    let share = 1. / known.len() as f64;
    known.into_iter().map(|l| (l, share))
        .chain((0..LANGUAGES.len()).filter(|&l| word.contains(|c| LANGUAGES[l].letters.contains(c))).map(|l| (l, LETTER))).collect()
}

/// The language of these words. None if they do not tell.
pub fn language_of(words: &[String]) -> Option<usize> {
    let mut sums = vec![0.; LANGUAGES.len()];
    for (l, n) in words.iter().flat_map(|w| votes(w)) { sums[l] += n; }
    let best = (0..sums.len()).max_by(|&a, &b| sums[a].total_cmp(&sums[b]))?;
    let next = (0..sums.len()).filter(|&l| l != best).map(|l| sums[l]).fold(0., f64::max);
    (sums[best] >= SURE && sums[best] >= CLEAR * next).then_some(best)
}

/// Whether the second model knows the language of the newest of these words. `before`: the last answer, which stays if they do not tell.
pub fn corrected(words: &[String], before: Option<bool>) -> Option<bool> {
    let last = |n: usize| &words[words.len().saturating_sub(n)..];
    let (yes, no) = sides(last(BACK));
    let back = |yes: f64, no: f64| yes >= SURE_BACK && yes >= SURE_BACK * no;
    if back(yes, no) { return Some(true); }
    let (yes, no) = sides(last(LONG_WINDOW));
    let wins = |a: f64, b: f64| a >= SURE && a >= CLEAR * b;
    if wins(no, yes) { Some(false) } else if if before == Some(false) { back(yes, no) } else { wins(yes, no) } { Some(true) } else { before }
}

/// What speaks for the languages that are corrected, and for the others.
fn sides(words: &[String]) -> (f64, f64) {
    let (mut yes, mut no) = (0., 0.);
    for word in words {
        match alphabet(word) {
            None => {}
            Some(Alphabet::Latin) => for (l, n) in votes(word) { if LANGUAGES[l].corrected { yes += n } else { no += n } },
            Some(a) => if a.second_knows() { yes += 1. } else { no += 1. },
        }
    }
    (yes, no)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn said(text: &str) -> Vec<String> { text.split(' ').map(bare).collect() }

    #[test]
    fn small_words_tell_the_language() {
        let code = |t: &str| language_of(&said(t)).map(|l| LANGUAGES[l].code);
        assert_eq!(code("Das ist nicht der Weg und"), Some("de"));
        assert_eq!(code("that is the way they do it"), Some("en"));
        assert_eq!(code("Je ne sais pas, les autres et vous non plus."), Some("fr"));
        assert_eq!(code("no lo sé, pero está muy bien"), Some("es"));
        assert_eq!(code("Okay, super, Meeting!"), None);
        assert_eq!((code("да нет это"), code("це її місто")), (Some("ru"), Some("uk")));
        assert_eq!((code("Nevíme to jistě, ale mohli být, když už"), code("नहीं हाँ")), (Some("cs"), Some(OTHER)));
    }

    #[test]
    fn only_known_languages_are_corrected() {
        let known = |t: &str| corrected(&said(t), None);
        assert_eq!(known("Das ist nicht der Weg und"), Some(true));
        assert_eq!(known("Điều này không phải là một"), Some(true));
        assert_eq!(known("月 の 表面"), Some(true));
        assert_eq!(known("Många tyska bakverk har också mandlar och andra nötter"), Some(false));
        assert_eq!(known("Înainte de sosirea trupelor nu mai avusese din anii"), Some(false));
        assert_eq!((known("Сплавите са смес"), known("नहीं हाँ")), (Some(false), Some(false)));
        assert_eq!(known("Okay, super, Meeting!"), None);
        assert_eq!(corrected(&said("on umbes viis ja on kohati"), Some(false)), Some(false));
    }
}
