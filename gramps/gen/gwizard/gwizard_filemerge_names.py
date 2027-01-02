#
# Gramps - a GTK+/GNOME based genealogy program
#
# Copyright (C) 2026  Kevin White
#
# This program is free software; you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation; either version 2 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU General Public License
# along with this program; if not, write to the Free Software
# Foundation, Inc., 51 Franklin Street, Fifth Floor, Boston, MA 02110-1301 USA.
#

"""
Given names that are one name in another language or a short form of it.

Emigrants went by both: a Giuseppe of the Italian records is the Joseph of the
American ones. The names are data, so they are not translated.
"""

# -------------------------------------------------------------------------
#
# Standard Python modules
#
# -------------------------------------------------------------------------
from __future__ import annotations
import functools
import unicodedata

# One name per line, in English, Italian, German, Latin and other forms, with
# its usual short forms. Male and female forms are kept apart. A short form can
# stand in several lines: Jack is John or James, Lena is Helena or Magdalena.
# Written without accents; the German umlauts both ways.
_MALE = """
adam adamo
adolph adolf adolfo adolphus dolph
albert alberto albrecht albertus al bert
alexander alessandro alexandre alejandro alex sandro alec aleck sandy
alfred alfredo al fred alf
alphonse alfonso alphonsus alfons alphonso al
ambrose ambrogio ambros
andrew andrea andreas andre andres andy drew
angelo angelus
anthony antonio anton antonius antoine tony nino toni
arthur arturo artur art
augustine agostino augustin augustinus gus
august augusto augustus gus gustl
bartholomew bartolomeo bartholomaus bartholomaeus bartolo bart
benedict benedetto benedikt benedictus
benjamin beniamino ben bennie benny
bernard bernardo bernhard bernardus bernie
blaise biagio blasius
carmine carmelo carmen
caspar gaspare kaspar casper jasper gaspar
charles carlo karl carl carolus carlos charlie charley chas chuck
christian cristiano kristian chris
christopher cristoforo christoph christof chris
ciro cyrus
clement clemente clemens klemens
conrad corrado konrad kurt
constantine costantino konstantin
cosmo cosimo cosmas
daniel daniele dan danny
david davide dave
dennis dionisio dionysius dionys
dominic domenico dominick dominik dominicus nick mimmo dom
donato donatus
edmund edmondo edmond ed eddie
edward edoardo eduard eduardo ed eddie ted ned
emil emilio emile aemilius
emmanuel emanuele manuel immanuel emanuel manny
ernest ernesto ernst ernestus ernie
eugene eugenio eugen gene
ferdinand ferdinando fernando ferd
florian floriano florianus
francis francesco franz franciscus francisco francois frank ciccio franco
frederick federico friedrich fredrick frederic frederik fridericus fred fritz freddy
gabriel gabriele
george giorgio georg georgius jorge georges jorg joerg
gerard gerardo gerhard gerhardus jerry gerry
gregory gregorio gregor gregorius greg
harold aroldo harald harry hal
henry enrico heinrich henricus enrique henri harry hank heinz hal
herman ermanno hermann
hubert uberto hubertus
hugh ugo hugo
ignatius ignazio ignaz ignatz
james giacomo jakob jacobus iacopo jacopo jaime jim jimmy jimmie jack jas
jacob giacobbe jakob jacobus jake
jerome gerolamo girolamo hieronymus geronimo jerry
joachim gioacchino jochen joaquin
john giovanni johann johannes joannes ioannes hans juan jean gianni jack johnny jno johan vanni
jonathan gionata jon
joseph giuseppe josef josephus jose peppe peppino beppe joe joey sepp jos pepe
julius giulio julio jules
lawrence lorenzo laurence lorenz laurentius larry
leo leone leon
leonard leonardo leonhard len
leopold leopoldo
louis luigi ludwig ludovicus luis lewis ludovico lou louie gigi aloysius alois aloisius
luke luca lukas lucas
mark marco markus marcus
martin martino martinus
matthew matteo matthaus matthaeus matt
matthias mattia mathias matt
maurice maurizio moritz mauritius morris
max massimo maximilian massimiliano maximus
michael michele michel miguel mike mickey mick
nicholas nicola niccolo nicolo nikolaus nicolaus nicolas klaus claus nick nicky cola
oscar oscarre oskar
otto ottone
pasquale pasqual paschal patsy pat
patrick patrizio patricius pat paddy
paul paolo paulus pablo
peter pietro petrus pedro pierre piero pete
philip filippo philipp phillip philippus felipe phil pippo
raffaele ralph raphael raffaello raphaele rafael
raymond raimondo raimund ramon ray
richard riccardo ricardo dick rick
robert roberto rupert ruprecht bob rob bobby
rocco roch rocky roy
roger ruggero ruggiero rudiger ruediger
rudolph rodolfo rudolf rudy
salvatore salvator sam salvador sal turi
samuel samuele sam
sebastian sebastiano bastian
serafino seraphin
severin severino
sigmund sigismondo siegmund sigismund
simon simone
stanley stanislao stanislaus
stephen stefano stephan stefan stephanus steven steve
sylvester silvestro silvester
theodore teodoro theodor ted theo
thomas tommaso tomaso tomas tom tommy thos
timothy timoteo timotheus tim
urban urbano
valentine valentino valentin
victor vittorio viktor vic
vincent vincenzo vinzenz vincentius vincente vince vinnie jim cenzo
vitus vito veit
walter gualtiero walther walt
william guglielmo wilhelm guillermo guillaume wilhelmus gulielmus will willy willie bill billy wm
"""

_FEMALE = """
adelaide adelheid adele heidi
agatha agata agathe
agnes agnese aggie
amelia amalia amalie emilia
angela angelina angiolina angelika
anne anna ann hannah annie nancy nannie annina nina anni hanna
annunziata nancy nunziata nunzia
antoinette antonia antonietta antonina tonie toni nettie netta
apollonia appolonia
assunta susie
augusta auguste gussie
barbara barbera babette babs
beatrice beatrix bea
bertha berta
bridget brigida brigitte brigitta biddy delia
camille camilla
carmela carmella carmen millie
caroline carolina karolina karoline carrie lina
catherine caterina katharina katherine catharine catarina kathryn catharina katarina kate katie kathe kaethe kitty rina cathy kathleen
cecilia cacilia caecilia cecily cecile celia zilla
charlotte carlotta lottie lotte
christine cristina christina kristina christiane tina stina chrissie
clara chiara klara clare claire
concetta tina connie concepcion concettina
constance costanza konstanze connie
crescentia crescenza kreszenz crescenzia
dorothy dorotea dorothea dora dolly dot dottie thea
edith editta edie
eleanor eleonora leonora eleonore ella nellie nell nora lenore
elizabeth elisabetta elisabeth elisa eliza elsa else liz lizzie betty betsy beth bessie elise liesel lisa lisbeth lise bettina elspeth libby
emily emilia emilie
emma ema
esther ester hester essie
eugenia eugenie jennie
eva eve
fanny francesca franziska frances francisca fannie fran frannie cecca franzi
filomena philomena philomene minnie fannie mena phyllis
florence fiorenza florentina flora flossie
frederica federica friederike frieda frida rike
gabriella gabriele gabrielle
genevieve genoveffa genoveva genovefa jennie
gertrude gertrud geltrude gertie trudy trude
giovanna jane joan johanna jean joanna jennie janet juana jeanne hanna hannah jenny johanne
helen elena helena helene ellen nellie nell lena leni
henrietta enrichetta henriette etta hattie
ida idda
irene irena
josephine giuseppa giuseppina josefa josepha josefine josefina josie jo peppina pina sepha josey fina
judith giuditta
julia giulia julie
juliana giuliana
juliet giulietta
katrina caterina katharina trina
laura lora
louise luigia luisa luise louisa ludovica lou lulu gina luigina aloisia
lucy lucia luzia lucie lucille
lydia lidia
magdalena maddalena magdalene madeline madeleine lena maggie magda
margaret margherita margarete margaretha margareta margaretta marguerite maggie peggy meg rita greta grete gretchen daisy madge marge margie gretel
marianne marianna mariana
martha marta
mary maria marie mariam molly polly mae may mamie mariuccia miriam marietta minnie mitzi
matilda matilde mathilde tillie mattie
michelina michelena
monica monika
nicoletta nicolina nicolette
paula paola pauline paolina paulina
philippa filippa
regina regine gina queenie
rosalie rosalia rosa rose
rose rosa rosina rosie
rosaria rosario sadie
sarah sara sally sadie
sophia sofia sophie
stella estella estelle
stephanie stefania stefanie
susan susanna susannah suzanne susanne sue susie
teresa theresa therese theresia terry tessie tess resi
ursula orsola ursel
veronica veronika vera fronie fronia
victoria vittoria viktoria vicky
vincenza vincentia jennie vinnie
virginia ginevra ginny jennie
walburga walpurga
wilhelmina guglielmina wilhelmine minnie mina willa
"""


def _folded(word: str) -> str:
    """Return a name without accents, dots and case."""
    plain = unicodedata.normalize("NFKD", word)
    return "".join(
        char for char in plain if char != "." and not unicodedata.combining(char)
    ).casefold()


def _index() -> dict[str, frozenset[int]]:
    """Return the numbers of the lines each name stands in."""
    found: dict[str, set[int]] = {}
    lines = [line.split() for line in (_MALE + _FEMALE).splitlines() if line]
    for number, names in enumerate(lines):
        for name in names:
            found.setdefault(name, set()).add(number)
    return {name: frozenset(numbers) for name, numbers in found.items()}


_LINES = _index()


@functools.lru_cache(maxsize=1 << 16)
def same_given_name(first: str, second: str) -> bool:
    """
    Return True when two words are the same given name, one perhaps in another
    language or a short form of it: "Giuseppe", "Joseph" and "Joe".
    """
    one, other = _folded(first), _folded(second)
    if not one or not other:
        return False
    return one == other or not _LINES.get(one, frozenset()).isdisjoint(
        _LINES.get(other, frozenset())
    )


def given_name_holds(fuller: str, other: str) -> bool:
    """
    Return True when one given name has every word of the other in order, in
    any language, an initial standing for a word: "Maria Giuseppa" holds
    "Josephine" and "Mary J.".
    """
    wanted = other.split()
    index = 0
    for word in fuller.split():
        if index == len(wanted):
            break
        name = wanted[index]
        initial = _folded(name)
        if same_given_name(name, word) or (
            len(initial) == 1 and _folded(word).startswith(initial)
        ):
            index += 1
    return index == len(wanted)
