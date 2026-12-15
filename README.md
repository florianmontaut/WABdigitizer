# ParamDigitizer

Numérisation des courbes de fiches techniques (datasheets) de composants : relevé manuel
ou semi-automatique (pinceau + couleur, à la manière de WebPlotDigitizer), ajustement
d'un modèle, export vers le logiciel de dimensionnement de convertisseurs.

Construit sur **qtsocle** (thème, options, démarrage, chemins, exécutable) et
**formules** (modèles ajustés, unités, tables `interp(x; ...)`).

## Lancer

```
pip install -r requirements.txt
pip install -e ..\qtsocle
python main.py
python -m pytest tests
```

## Utilisation

Démarches pas à pas (modèle thermique PLECS depuis une datasheet…) : voir le
[guide d'utilisation](docs/guide.md). Ce README décrit chaque commande.

1. **Image** : `Ctrl+I`, `Ctrl+V` (capture d'un PDF) ou glisser-déposer. Un composant
   regroupe plusieurs graphiques (VCE(IC), Eon(IC), Coss(VDS)...).
2. **Calibrer** (`C`) : cliquer l'origine **O** (croisement des axes), **X2** sur l'axe X
   et **Y2** sur l'axe Y, puis saisir les valeurs (X et Y à l'origine, X2, Y2 ; axes log
   possibles). X2 est ramené à la hauteur de O et Y2 à son abscisse : un clic
   approximatif suffit, l'aperçu suit la souris.
   Graphique tourné, ou axes qui ne se croisent pas à l'origine : décocher Options ›
   Numérisation › « Repère orthonormé » pour pointer 4 points libres X1, X2, Y1, Y2.
   L'aperçu en unités physiques est à droite de l'image (écrans larges).
3. **Relever** une courbe :
   - à la main (`A`) : clic = point, glisser = déplacer ; `D` : supprimer ;
   - ou automatiquement : pinceau (`B`) le long de la courbe, pipette (`P`) sur la courbe
     (ou « Couleur dominante du masque »), puis **Extraire** (`Ctrl+E`). L'œil affiche
     les pixels retenus.
   - ou **Suivre la courbe** (`F`) : un clic sur la courbe la suit dans les deux sens
     (croisements traversés, trous des tirets et pointillés franchis, arrêt aux coudes)
     et remplace ses points ; `Maj+clic` ajoute le morceau suivi bout à bout (flanc
     vertical d'une SOA après le coude). Toute image, pas seulement les imports PDF.
   - deux courbes relevées comme une seule (allers-retours en dents de scie) : peindre au
     pinceau les points de l'une, puis **Séparer les points du masque** (`Ctrl+Shift+X`) :
     ils forment une nouvelle courbe (une seule étape d'annulation).
   - une courbe relevée en plusieurs morceaux : les sélectionner dans l'arborescence
     (`Ctrl+clic`), puis **Fusionner les courbes** (menu contextuel, `Ctrl+Shift+J`) :
     morceaux reliés bout à bout en une seule courbe (une seule étape d'annulation).
   - **retoucher une partie des points** : `Ctrl` + glisser sur l'image (tous les modes
     sauf la calibration) sélectionne les points de la courbe active dans le rectangle
     (`Ctrl+Maj` : ajout ; `Ctrl+clic` sur un point : l'ajoute ou le retire, dans le vide :
     vide la sélection ; `Échap` en navigation aussi). Les lignes de la table se
     sélectionnent aussi (`Maj` / `Ctrl+clic`) ; clic droit dans la table : **Sélectionner
     tout** (`Ctrl+A`), **Copier la sélection** (`Ctrl+C`, X et Y pour Excel). Menu **Points** (aussi au clic droit sur
     l'image, dès qu'une courbe ou des points sont choisis ; glisser au bouton droit reste
     le zoom) :
     - **Supprimer** (`Suppr` sur l'image ou la table) ;
     - **Décimer** (`Ctrl+Shift+D`) : 1 point sur n, Douglas-Peucker (tolérance en
       pixels) ou espacement minimal ; les bouts de chaque morceau sélectionné restent ;
     - **Lisser / filtrer** (`Ctrl+Shift+F`) : moyenne glissante, Savitzky-Golay (garde
       mieux les coudes) ou médiane (retire les points aberrants), sur Y seulement, en
       coordonnées calibrées (log sur un axe log) ; les voisins hors sélection servent de
       contexte, le morceau se raccorde sans marche.

     Aperçu en direct sur l'image (croix vertes) ; sans sélection, toute la courbe.
     Chaque action est une seule étape d'annulation (qui rend la sélection). Le modèle
     ajusté n'est pas recalculé.
4. **Paramètres** du graphique et unités des axes dans le panneau de droite (voir
   ci-dessous) ; la **condition** d'une courbe reste une note libre (« f = 1 MHz »).
5. **Modèle** (`Ctrl+M`) : formule de x (`a*x^b`, `v0 + r*x + k*x^b`...) ajustée sur les
   points ; courbe du modèle en pointillés sur l'image pour vérification.
6. **Enregistrer** (`*.pdig.json`, image comprise) et **publier** dans la librairie
   (`Ctrl+Shift+P`).

Clavier (cliquer d'abord dans l'image) :

| Touche | Effet |
|---|---|
| Flèches | calibration : dernier repère placé, ou repère cliqué ; ajout : point sélectionné. Un pixel de l'écran par appui (Maj ×10, Ctrl ×0,1) : plus on zoome, plus le déplacement est fin |
| Suppr | supprime les points sélectionnés par zone (tous les modes), sinon le point sélectionné (mode ajout) |
| Ctrl + glisser | sélectionne les points dans le rectangle (Ctrl+Maj : ajout) |
| Tab / Maj+Tab | mode ajout : point suivant / précédent ; autres modes (et dans l'arborescence) : courbe à compléter suivante / précédente |
| Ctrl+Z / Ctrl+Y | annuler / refaire : points (ajout, déplacement, suppression, extraction, table), calibration, coups de pinceau, courbes et graphiques |

Le point sélectionné (cerclé) est le dernier placé ou cliqué, ou la ligne choisie dans la
table. En mode calibration, un clic sur un repère existant le sélectionne : il se glisse
ou s'ajuste aux flèches, la calibration est recalculée.

Méthodes d'extraction :

| Méthode | Résultat |
|---|---|
| Fenêtre glissante | un point tous les dx pixels (algorithme « Averaging Window » de WPD) |
| Grille de X imposée | points aux X de la grille du graphique, commune à toutes ses courbes ; interpolation dans l'espace log sur un axe log |
| Squelette | squelette des pixels, simplifié (Douglas-Peucker) |

## Groupes de graphiques

L'arborescence classe les graphiques par **groupe** (dossiers), préparation des futurs
modèles à plusieurs variables (VCE(IC, VGE, Tj)…) :

| Groupe | Graphiques |
|---|---|
| Conduction | sortie VDS(ID) / VCE(IC), chute de tension v(i), diode, transfert ID(VGS), RDS(on) |
| Commutation | énergies Eon, Eoff, Erec |
| Grille | capacités, charges |
| Thermique et limites | impédance thermique Zth, aire de sécurité (SOA) |
| Autre | le reste (temps de commutation, pour l'instant) |

Chaque graphique a un **type** (sa représentation : sortie, RDS(on), énergies…) : celui
reconnu par l'import PDF, sinon déduit des grandeurs et unités de ses axes ; le
**groupe** suit le type (ou le rôle PLECS). Pour le changer : **glisser** le graphique
sur un autre groupe, ou listes **Type** / **Groupe** des propriétés du graphique (un
choix fait à la main est gardé ; sinon type et groupe suivent les axes). **Variables**
(propriétés, et infobulle dans l'arborescence) résume ce que couvre le graphique :
« ID(VDS) · VGS : 6, 8, 10 V · Tj = 25 °C ». Groupe et type sont enregistrés dans le
projet et dans la fiche JSON (`"group"`, `"kind"`).

### Paramètres d'un graphique

Les grandeurs dont dépendent les courbes en plus de x (VGS, Tj, VDS...) se **déclarent
une fois par graphique** : propriétés du graphique, groupe **Paramètres**, bouton
**Ajouter un paramètre** ; chacun a un **symbole**, une **unité** et une **valeur**.

- Valeur remplie : commune à toutes les courbes (Tj = 25 °C sur une caractéristique
  de sortie).
- Valeur vide : paramètre **variable** ; chaque courbe a alors sa ligne de saisie
  (« VGS (V) ») dans ses propriétés.
- **Déduire des courbes** déclare ce qui est écrit dans les conditions et les noms
  (« VGS = 10 V ») ; l'import PDF le fait de lui-même.
- Une courbe nommée par sa seule valeur (« -2 V ») reçoit la valeur du paramètre variable
  de même dimension (VGS en V), s'il est le seul : à la déclaration du paramètre, à
  « Déduire des courbes » et à l'import. Une valeur déjà saisie n'est jamais remplacée ;
  deux paramètres variables de même dimension (VGS et VDS) : rien n'est deviné.
- Un symbole est comparé sans casse ni indices (VGS = V_GS = Vgs, Tvj = Tj) : une même
  grandeur déclarée deux fois, une unité inconnue ou une valeur de courbe manquante sont
  signalées dans la barre d'état. Clic droit sur un paramètre : le retirer.

Les courbes sont nommées partout (arborescence, légende de l'aperçu, comparateur, CSV)
par leur nom suivi des valeurs des paramètres variables : « Courbe 1 · VGS = 10 V ». Ce
que le nom dit déjà n'est pas répété ; une valeur manquante s'affiche « VGS = ? », en
orange dans l'arborescence. **Tab** (dans l'arborescence, ou sur l'image hors ajout de
points et calibration) passe à la courbe à compléter suivante, Maj+Tab à la précédente,
dans l'ordre de l'arborescence (aussi : Numérisation > Courbe à compléter suivante) ; la
barre d'état dit ce qui manque. La condition passe en infobulle. Un graphique sans paramètre
déclaré garde l'affichage « nom (condition) ».

Ces paramètres servent aux fonctions tabulées, à `curve()`, au résumé **Variables** et à
l'export PLECS ; ils sont écrits dans la fiche JSON (`"parameters"` du graphique et de
chaque courbe). Dès qu'un graphique a une déclaration (même vidée), elle seule compte :
un paramètre retiré ne revient pas des conditions. Un graphique jamais déclaré (anciens
projets) est encore lu dans les conditions et les noms de ses courbes. Une plage
(« VGS = -5 to 18 V ») n'est jamais prise pour une valeur. Les champs Tj (°C) et Tension (V) des anciennes versions
deviennent des paramètres déclarés à l'ouverture.

## Fonctions tabulées

**Outils > Fonctions tabulées...** (Ctrl+Shift+L) assemble un réseau de courbes en une
fonction à plusieurs variables, comme les tables de PLECS : par exemple
ID(VDS; VGS; Tj) depuis les caractéristiques de sortie à 25 °C et à 175 °C.

- **Nouvelle fonction** part du graphique choisi dans la fenêtre principale et des
  graphiques de même type et de mêmes grandeurs (le même réseau à d'autres
  températures). Les variables sont les paramètres déclarés des graphiques (à défaut,
  les conditions et noms des courbes) : celle du réseau d'abord, puis celles qui changent
  d'un graphique à l'autre ; un paramètre constant est seulement noté.
- **Définition** : graphiques sources, **axes échangés** (VDS(ID) depuis ID(VDS), comme
  la conduction PLECS), **prolongement** au-delà des points relevés (aucun, linéaire,
  constant), grille de x (nombre de points, plage relevée ou bornes saisies).
- **Coupe** : une courbe par valeur du premier paramètre, les autres choisis par les
  listes au-dessus du graphique ; points relevés en marqueurs, parties prolongées en
  tirets. La **table** dessous donne les valeurs de la coupe, cases colorées selon leur
  origine : relevée, interpolée entre deux courbes (combinaison sans courbe), prolongée,
  vide. **Copier la table** : collage dans Excel.

Les fonctions sont enregistrées dans le projet (leur définition : la table est
reconstruite depuis les courbes), et dans la fiche JSON exportée ou publiée (`"tables"`,
la table elle-même au format « ParamDigitizer table v1 » : axes, valeurs, origine des
cases ; une fonction qui ne se construit pas est signalée à la publication).

**Dans les calculs entre signaux**, `table([F1]; x; VGS; 15; Tj; [Tj])` évalue la
fonction : x puis chaque paramètre par une paire « symbole; valeur », dans n'importe quel
ordre (symboles sans casse ni indices). Une valeur est un nombre en SI ou un signal,
converti dans l'unité de l'axe (mV -> V). Interpolation multilinéaire (log sur un axe
log), `nan` hors de la table ; résultat dans l'unité de la grandeur de sortie. La
fonction du composant ouvert se désigne par son nom ([F1]), celle d'un composant de la
librairie par [Référence:F1]. La fenêtre des fonctions donne l'appel à écrire
(`table([F1]; VDS; VGS; …; Tj; …)`).

## Importer une datasheet PDF

Fichier › **Importer une datasheet PDF...** (`Ctrl+Shift+O`, ou glisser-déposer un
`.pdf`) : les graphiques d'une datasheet **vectorielle** (la plupart des datasheets
récentes) sont lus dans les tracés et le texte du PDF, sans passer par une image, et
forment un **nouveau composant**, à vérifier puis enregistrer ou publier.

La fenêtre d'import montre :
- le **composant** : référence, fabricant et catégorie lus en première page
  (modifiables) ; pour un **module IGBT + diode**, la partie importée (IGBT ou Diode :
  deux composants, un import chacun ; référence « … (diode) ») ;
- les **graphiques** trouvés : page, nom, caractéristique reconnue (sortie, transfert,
  diode, énergies, Zth, capacités, SOA…), **rôle PLECS** proposé (modifiable), axes,
  courbes, points à vérifier ; à cocher ;
- l'**aperçu** du graphique choisi (courbes lues par-dessus l'image), ses courbes avec
  leurs conditions, ses avertissements.

Ce qui est lu :
- **Graphiques** : repérés par leur cadre et leur grille ; image = diagramme rendu
  (200 dpi) et recadré.
- **Calibration** automatique : graduations lues (exposants 10^n, virgule décimale, axes
  log), ajustement sur toutes les graduations ; repères posés sur les graduations
  extrêmes.
- **Courbes** : sommets exacts du PDF (pas de rééchantillonnage), morceaux et pointillés
  recollés (jamais à un point où partent plusieurs courbes) ; tracés en double écartés.
  Nom : étiquette posée près de la courbe (encadrée ou non), ou entrée de légende
  rapprochée par la couleur, le pointillé, l'épaisseur.
- **Axes** : grandeur (symbole : « ID » de « Drain Current : ID ») et unité (« ºC » ->
  « °C », « P.U. » -> sans unité) ; titres sur une ou deux lignes, tournés ou au-dessus
  de l'axe.
- **Conditions** de chaque courbe : son étiquette (« 8 V » + « parameter: VGS » ->
  « VGS = 8 V »), puis les conditions du graphique (légende de la figure, encadrés :
  « Tj = 25 °C », « VCE = 600 V ») ; Tj renseignée. Les lettres dessinées des
  conditions sont reconstituées (« _j = 25 °C » -> « Tj = 25 °C »).
- **Plages et listes** (« VGS = 6~18 V, 2 V step », « VGS = 12, 14, 16, 18 V », encadré
  d'une valeur par ligne) : une valeur par courbe sans étiquette, dans l'ordre du courant
  (sortie, transfert, diode), signalé « à vérifier ».
- **Énergies** : Eon et Eoff (ou Erec) d'un même graphique séparés en deux graphiques
  (même image), un rôle PLECS chacun.
- **Rôles PLECS** proposés : conduction (caractéristique de sortie ou v(i), une courbe
  par température ; diode d'un module : partie Diode), fermeture (Eon(i)), ouverture
  (Eoff(i), Erec(i) de la diode). Un réseau de courbes selon VGS à une seule température
  n'a pas de rôle (pas une table PLECS).

**Graphiques incorporés en image** (graphiques Excel collés, par exemple IMW120R045M1) :
repérés comme graphiques (grande image avec un cadre quadrillé et des graduations ; les
dessins du boîtier sont écartés), avec leur nom, leurs conditions et leur caractéristique
d'après la légende de la figure, les axes d'après « ISD = f(VSD) » (unités V, A, °C, W
seulement : à vérifier). Les **graduations sont lues** dans l'image (sans moteur d'OCR :
chiffres comparés à ceux des polices du système) et doivent former une suite régulière
(arithmétique, ou géométrique : échelle log) ; une graduation mal lue est corrigée par
les autres. Le graphique arrive **calibré** sur la première et la dernière graduation de
chaque axe, encadrées dans la fenêtre avec leur extrait : un champ vide garde la valeur
lue (en gris), une saisie la remplace. Lecture incohérente : valeurs à saisir (sinon
import sans calibration). Les **courbes sont relevées automatiquement** (sans GPU ;
analyse d'une datasheet de 20 graphiques en image : environ 4 s) : suivi colonne par
colonne, croisements, tirets et pointillés reliés en une seule polyligne, parties raides
(flanc d'une SOA) ; texte, traits de rappel
des étiquettes, échantillons de légende et grille écartés. **Courbes nommées** d'après
l'image : la **légende** (échantillon de trait + texte : « Eoff », « Ciss », « 25°C »,
appariés par le style du trait), les **étiquettes** à trait de rappel (le trait est suivi
jusqu'à la courbe) ; les valeurs d'un paramètre (« 19V »… « 7V », « VGS=0V ») sont
attribuées dans l'ordre du courant (sortie, transfert, diode), à vérifier. Textes lus
sans moteur d'OCR (caractères comparés aux polices du système, mots confrontés à un
vocabulaire). Le sens suit : « VGS = 19 V » (paramètre de la légende de la figure), Tj
(« 25°C »), Eon / Eoff séparés et rôles PLECS proposés. Sinon « Courbe 1 (plein) »…
À vérifier : courbes qui se touchent longtemps ou presque superposées (fusionner,
séparer, reprendre au pinceau).

**Saisie manuelle** (bouton **Saisie manuelle...** de la fenêtre d'import) : pour
compléter l'extraction automatique. Les pages du PDF s'affichent (page précédente /
suivante : boutons ou touches `Page préc.` / `Page suiv.` du clavier ; `Ctrl` + molette : zoom) ; on trace un **cadre**
autour d'un graphique (graduations comprises), comme avec l'outil Capture de Windows.
Les zones déjà extraites sont **grisées**, les zones désignées **teintées en bleu** ;
**clic droit** sur une zone bleue : retirée (aussi une zone déjà importée). À la
validation, chaque zone est lue : d'abord comme un graphique **vectoriel** (analyse
limitée à la zone), sinon comme un graphique **en image** (graduations, courbes) ; si
rien n'est reconnu, le graphique arrive avec l'image seule, à **calibrer et relever dans
l'application**. Nom d'après la légende numérotée la plus proche (« Figure 3. … » et
ses conditions), sinon « Page 5, zone 1 ». Les zones ajoutées sont cochées et marquées
« (manuel) » dans la table. Un PDF sans graphique reconnu (scanné) ouvre la fenêtre
d'import vide, pour la saisie manuelle. Aucune dépendance de plus : les pages sont
rendues par pypdfium2, déjà utilisé.

Limites : PDF scanné (rien n'est lu automatiquement) ; courbes de même style
sans étiquette (à nommer) ; étiquettes absentes à la source (ST : seulement les courbes
extrêmes) ; datasheets anciennes tout en noir à pointillés dessinés tiret par tiret
(FF300R12KT4) : calibration juste, courbes et étiquettes à reprendre.

PDF scanné : rien n'est trouvé automatiquement ; saisie manuelle, ou capturer les
graphiques (`Ctrl+V`) ou les ajouter comme images. Paquets facultatifs : `pdfminer.six`, `pypdfium2` (et `matplotlib` pour les
tests) ; sans eux, la commande est grisée. Depuis Python :
`component, warnings = model.pdfimport.import_pdf("datasheet.pdf")`.

## Importer une capture d'oscilloscope (Tektronix)

Fichier › **Importer une capture d'oscilloscope...** (`Ctrl+Shift+T`) : écran sauvegardé
par un oscilloscope Tektronix (MSO / MDO, DPO7000 sous TekScope 10.5, PNG). Une capture glissée ou collée (`Ctrl+V`)
est aussi reconnue : l'application propose de la numériser plutôt que de l'ajouter comme
image. Sans moteur d'OCR, en une seconde environ :

- **Voies** CH1 (jaune), CH2 (cyan), CH3 (magenta), CH4 (vert), reconnues à leur couleur.
- **Réglages** lus dans le panneau : échelles verticales (« 200V/div », « 5.0a/div »),
  base de temps ; capture **zoomée** (10 % / 90 %) : la vue complète du haut est ignorée,
  la vue zoomée numérisée avec ses bornes (« 10.0µs −38.0µs 62.0µs »).
- **Zéro** de chaque voie : sa pastille au bord gauche (une pastille cachée sous une autre
  est retrouvée d'après la table des mesures, sinon le niveau le plus fréquent, à
  vérifier) ; **t = 0** au repère de déclenchement ▼.
- **Tracés** : la courbe médiane de chaque voie, colonne par colonne ; noms de voies écrits
  dans la grille, curseurs, repères et flèches écartés ; parties cachées par une autre voie
  laissées en trou (signalé).
- **Contrôle** : les mesures affichées (High, Max, Min…) sont recalculées sur les tracés,
  écart signalé au-delà de 3 % de l'écran.

La fenêtre d'import montre les voies (à cocher ; nom, échelle et unité modifiables), la
base de temps (modifiable) et l'aperçu des tracés lus sur la capture. Résultat : un
**nouveau composant**, un graphique par voie sur la même image, calibré (temps en s,
valeur dans l'unité de la voie) ; mesures de l'écran et points à vérifier dans les notes.
Courbes superposées (même niveau, même allure) : à reprendre à la main (pinceau, Suivre la
courbe, Séparer). Voies REF / MATH : pas encore.

**Séance TektroWizard** : une capture prise dans le dossier d'une séance de TektroWizard
(avec son `index.json`) est calibrée d'après les réglages lus en GPIB au moment de la
capture, prioritaires sur l'écran : échelles, zéros (même cachés ou rognés au bord de la
grille), unités, noms donnés aux voies sur l'oscilloscope, base de temps, bornes de la vue
zoomée (séances récentes ; sinon lues à l'écran, à vérifier). L'image ne sert plus qu'aux
tracés.

### Importer une séance entière

Fichier › **Importer une séance d'oscilloscope...** (`Ctrl+Shift+E`) : choisir le dossier
d'une séance TektroWizard (glisser le dossier ou son `index.json` sur la fenêtre fait de
même). La fenêtre d'import liste les captures (heure, origine déclenchement / manuelle,
vue simple ou zoomée, base de temps, nombre de points à vérifier) et les lit en
arrière-plan ; la liste se remplit au fur et à mesure.

- **Captures** à cocher : toutes par défaut, « Déclenchements seuls » pour écarter les
  captures manuelles ; une capture illisible est signalée et décochée.
- **Voies** communes à la séance : à cocher, nom modifiable (nom donné sur
  l'oscilloscope par défaut), unité des réglages GPIB, sinon lue à l'écran.
- **Aperçu** de la capture choisie avec ses tracés lus, et ses points à vérifier.

Résultat : **un projet pour la séance**. L'arborescence range chaque capture dans un
dossier (« 0002 · 13:10:30 · man. · zoom 5 ms/div »), une courbe par voie
(« 0002 V_HT ») ; les voies d'une capture partagent son image (écrite une fois dans le
projet). Les calculs entre signaux et le comparateur travaillent d'une capture à l'autre,
par exemple `[0002 V_HT] * [0002 I_PH1]`. Notes du composant : un paragraphe par
capture.

## Calculs entre signaux

Outils › **Calculs entre signaux...** (`Ctrl+Shift+M`), fenêtre à côté de la
numérisation : formules sur les courbes du composant ouvert (graphiques calibrés, abscisse
= temps), comme les voies MATH d'un oscilloscope ou les voies calculées du GLviewer.

| Formule | Résultat |
|---|---|
| `[CH1]*[CH4]` | puissance instantanée (unité déduite : W) |
| `integ([P])` | énergie cumulée (J) ; `[P]` : voie calculée plus haut |
| `integ([CH1]*[CH4]; 0; 2e-6)` | énergie entre deux instants (nombre, J) |
| `deriv([CH1])`, `movavg([CH1]; 15)` | dérivée (V/s), moyenne glissante sur 15 points |
| `mean`, `rms`, `pkpk` (`x` ou `x; t1; t2`) | moyenne, valeur efficace, crête-crête (nombres) |
| `curve([S25K420]; [CH4])` | caractéristique d'un composant : tension de la varistance au courant de CH4 (V) |
| `curve([S25K420]; [CH1]; inverse)` | courbe réciproque : courant de la varistance à la tension de CH1 (A) |
| `curve([IKW40N120:Sortie]; [CH4]; VGE; 15; Tj; 150)` | courbe d'un réseau choisie par ses paramètres |
| `[CH4]*table([IMLT:F2]; [CH4]; VGS; 18; Tj; 100)` | pertes de conduction i·VDS(i) avec F2 = VDS(ID; VGS; Tj) (axes échangés), à 100 °C ; un paramètre peut aussi être un signal (voir Fonctions tabulées) |
| `if(deriv(movavg([CH4]; 25)) < 0; curve([S25K420]; [CH4]))` | condition : tension de la varistance seulement quand le courant descend (sinon rien) |
| `if(t > 2.1e-3 and [CH4] > 1; [CH1]; 0)` | `< <= > >= == !=`, `and or not`, `if(condition; si vrai; si faux)` (si faux omis : rien, `nan`) |

Signaux entre crochets : `[Vce]` (graphique d'une seule courbe, ou courbe de nom unique),
`[Graphique:Courbe]` ; `t` (ou `time`) : le temps en s ; fonctions de formules (`sin`,
`exp`, `sqrt`, `abs`, `interp`...). Nombres en unités SI (`2e-6`, pas `2 µs`).

**Courbes de composants** (`curve([courbe]; x)`) : une courbe y(x) du composant ouvert ou
de la librairie devient une fonction. Désignation : `[Référence]` (composant d'une seule
courbe), `[Référence:Courbe]`, `[Référence:Graphique]`, `[Référence:Graphique:Courbe]` ; les
courbes du composant ouvert aussi sans référence, et elles passent avant la librairie.
Interpolation dans l'espace de la courbe (log sur un axe log), rien hors de la plage
relevée (`abs(...)` pour un courant négatif) ; x converti dans l'unité de l'axe X de la
courbe (mA -> A), résultat dans l'unité de son axe Y. Option `inverse` (3e argument) :
courbe réciproque x(y), axes échangés, pour une courbe strictement monotone.
Paramètres « symbole; valeur » (`VGE; 15`, `Tj; 150`, dans n'importe quel ordre, nombres
en SI) : choisissent une courbe d'un réseau d'après ses paramètres déclarés (à défaut sa
condition ou son nom, « VGE = 15 V, Tj = 150 °C » ; sans casse ni indices, Tvj = Tj). Un nom qui désigne
plusieurs courbes sans les départager donne une erreur qui liste les valeurs possibles.
Une valeur entre deux courbes (`VGS; 8.5` entre 8 V et 9 V) donne une courbe interpolée
linéairement entre elles à chaque x (en log sur un axe Y log), sur leur plage commune,
signalée « (!) » ; deux paramètres : interpolation bilinéaire ; pas d'extrapolation. La
librairie est relue par
**Actualiser**.

- **Signaux non synchrones** : les signaux utilisés sont interpolés sur la base de temps
  du plus fin d'entre eux, sur leur intervalle commun (rien d'extrapolé), ou sur un pas
  propre ; signal plus lent et trous (parties cachées d'une capture) signalés « (!) ».
- **Unité** : déduite de la formule (W, J, V/s…), ou saisie.
- **Fenêtre** : signaux du composant à cocher (tracés), voies calculées (nom, formule,
  unité, base de temps, couleur, affichée, état : ✓ unité, valeur d'un résultat en nombre,
  ou ⚠ erreur), curseur et valeurs lues, export CSV des signaux tracés. **8 tracés au
  plus** (signaux cochés et voies calculées affichées) : les signaux au-delà arrivent
  décochés, cocher un 9e est refusé (message en bas de la fenêtre).
- **Axes** (liste de la barre d'outils) : un axe par unité (par défaut), un axe par voie
  (axe à la couleur de sa voie : une voie de 10 V lisible à côté de voies de 1000 V), axe
  unique, ou graphiques séparés par unité. Molette dans le graphique : zoom en temps ;
  déplacement : toutes les courbes ensemble ; molette ou glissement **sur un axe** : son
  échelle seule.
- **Échelle** (arbre sous les voies calculées) : axe choisi (cliquer un signal le choisit
  aussi), automatique, min / max, pas des graduations et sous-graduations (0 :
  automatique), grille (premier axe seulement par défaut). Réglages gardés pendant la
  session ; « Échelles automatiques » ajuste de nouveau tous les axes.
- Les voies calculées sont **enregistrées dans le projet** (pas dans la fiche), recalculées
  à chaque modification des courbes.

## Exports

| Export | Pour |
|---|---|
| Courbes du graphique (CSV) | Excel |
| Grille de X commune (CSV) | tables 2D (PLECS...) |
| Fiche du composant (JSON, `ParamDigitizer component v1`) | logiciel de dimensionnement : valeurs physiques, unités, conditions, modèles, sans images. Fichier isolé ; pour la librairie : Publier |
| Copier la courbe en table formules | `interp(x; x1; y1; ...)` collé dans une formule |
| Composant pour PLECS (XML) | description thermique PLECS (`SemiconductorLibrary` 1.1) : pertes en conduction, à la fermeture, à l'ouverture, modèle de Foster |

### Export PLECS

- Catégorie du composant : IGBT, MOSFET, JFET (exporté comme MOSFET, signalé), Diode
  ou Thyristor.
- Chaque graphique reçoit un **rôle PLECS** : conduction v(i), Eon(i) ou Eoff(i) / Err(i).
  La conduction accepte une caractéristique de sortie i(v) (axes échangés à l'export)
  et le 3e quadrant (valeurs absolues).
  Unités contrôlées (courant en A ou multiple, énergie en J ou multiple, tension en V).
- Chaque courbe a sa **température** et, pour les énergies, sa **tension de commutation** :
  paramètres déclarés du graphique (Tj ; VCE, VDS, VCC, VDD, VR, VKA, VDC ou Vbus),
  sinon lus dans la condition (« Tj = 125 °C, VCE = 600 V »).
- Toutes les courbes sont rééchantillonnées sur un axe de courant commun (saisi, ou
  automatique) ; options : point (0, 0), ligne 0 V d'énergie nulle, facteur de sécurité
  `Csecu`, modèle thermique de Foster (lignes « R tau »).
- **Sources** (Export PLECS › Sources) : une table peut venir d'une **fonction tabulée**
  au lieu des graphiques du rôle, par exemple la conduction VDS(ID; VGS; Tj) d'un réseau
  de sortie. Ses variables qui ne sont pas des axes PLECS (VGS…) prennent les
  **paramètres imposés** (« VGS = 18 V », interpolés entre deux courbes au besoin) ;
  Tj et la tension de commutation deviennent les axes de la table.
- **Loi en Rg** : une fonction E(RG; Tj), tirée du graphique « E = f(RG) » de la
  datasheet, donne le rapport E(Rg)/E(Rg de test) écrit en table personnalisée
  (`Rgon_table`, `Rgoff_table` ; `Rgrec_table` pour l'Err d'une diode) et la formule
  `E*lookup('Rgon_table', Rgon, T)`. La variable Rgon vaut par défaut la Rg de test (lue
  dans les paramètres des graphiques d'énergie, « RG = 2,5 Ω », ou saisie) ; ses bornes
  sont celles de la table. PLECS extrapole linéairement : les températures de la loi
  sont répétées 100 °C au-delà de ses bornes, pour que le rapport reste constant en
  dehors.
- **Modèle thermique de Foster** : « Ajuster Foster sur la Zth » prend la courbe à
  impulsion unique du graphique d'impédance thermique (nommée « single pulse », sinon la
  plus basse ; les courbes à rapport cyclique D = 0,5, « 0.2 »… ne servent pas) et
  l'approche par Σ R·(1 − exp(−t/τ)) : τ sur une grille logarithmique (12 par décade,
  une demi-décade de marge), R ≥ 0 par moindres carrés non négatifs en écart relatif,
  grappes de τ fondues jusqu'au nombre de termes voulu (4 par défaut), puis τ et R
  affinés ensemble. Les lignes « R tau » remplissent le modèle thermique ; le modèle est
  tracé sur la courbe (annulable) ; Rth et écart maximal dans la barre d'état.
- **Exposant Kv** : quand la table n'a qu'une tension Vref, `E*(max(v,0)/Vref)^Kv` au
  lieu de la ligne 0 V (énergie proportionnelle à v) ; avec plusieurs tensions, PLECS
  interpole entre elles et Kv est ignoré (signalé).

## Librairie de composants

Panneau « Librairie » sous la fenêtre (`Ctrl+L` pour l'afficher ou le masquer), menu
Librairie. Le dossier est l'option Général › « Répertoire de la librairie » (un partage
réseau pour une librairie commune).

**Décimation automatique à l'import** (Options › Numérisation) : les courbes d'une
datasheet PDF ou d'une capture d'oscilloscope qui dépassent le nombre de points maximal
(500 par défaut) sont simplifiées par Douglas-Peucker à 1 pixel : sans écart visible sur
l'image, beaucoup moins de points. Désactivable dans le même onglet.

**Fenêtres détachées** (menu Affichage, ou menu contextuel de l'aperçu / de la
librairie) : l'aperçu en unités physiques et la librairie peuvent passer dans leur propre
fenêtre (barre des tâches, plein écran, second écran) ; fermer cette fenêtre les remet à
leur place. Annuler, Refaire, Enregistrer et Quitter y restent actifs ; la position et la
taille sont gardées pendant la session.

```
<librairie>/<Catégorie>/<Référence>.json         fiche (lue par le logiciel de dimensionnement)
<librairie>/<Catégorie>/<Référence>.pdig.json    projet source : image, calibration, masques
<librairie>/<Catégorie>/<Référence>.xml          description PLECS (si un graphique a un rôle PLECS)
<librairie>/_corbeille/<date>/...                composants supprimés ou remplacés
```

- **Publier** (`Ctrl+Shift+P`) : écrit les trois fichiers du composant ouvert. Il faut
  une référence (ou un nom) ; sans catégorie : « Sans catégorie ». Une autre entrée de
  même référence est remplacée après confirmation, ses fichiers vont à la corbeille.
  Un projet sans fichier, ou ouvert depuis la librairie, devient celui de la librairie :
  republier après une correction met l'entrée à jour sans question, et un changement
  de catégorie la déplace.
- **Ouvrir** (double-clic) : le projet source, pour vérifier ou corriger les relevés.
  Une fiche seule (sans projet, en gris) s'ouvre en **lecture seule** : pas d'image
  d'origine, ses courbes et modèles sont redessinés sur un fond quadrillé ; table,
  aperçu, exports CSV et comparaison disponibles, rien n'est modifiable (titre
  « [lecture seule] »). Une fiche s'ouvre aussi par Ouvrir un projet ou glisser-déposer.
- **Comparer** : le comparateur s'ouvre, les courbes des composants choisis cochées
  (Ctrl+clic ou Maj+clic pour en choisir plusieurs ; caractéristique la plus partagée).
- **Mettre à la corbeille**, **Afficher dans l'explorateur**, **Actualiser**.
- Filtre sur toutes les colonnes ; colonnes triables. Les fichiers rangés à la main
  (à plat, autres sous-dossiers) sont lus aussi ; un fichier illisible ou une référence
  en double est signalé sous la table (détail en infobulle).

## Comparer des composants

Outils › Comparer des composants (`Ctrl+Shift+K`), fenêtre à côté de la numérisation.

- Composants lus : ceux de la **librairie** (fiche, sinon projet : un composant publié
  n'est lu qu'une fois), fichiers ajoutés à la main, et le composant ouvert.
- **Caractéristique** : les courbes sont comparables quand leurs axes ont les mêmes
  dimensions physiques, quel que soit le type de composant : VCE(IC) d'un IGBT, VDS(ID)
  d'un MOSFET et VF(IF) d'une diode sont toutes « tension en fonction de courant ». Les
  unités sont converties vers celles de la première courbe cochée (kA, mV, µJ...).
- Cocher les courbes voulues (filtre par nom, catégorie, condition).
- **Curseur** vertical (déplaçable ou saisi) : valeur de chaque courbe, écart absolu et
  relatif à une courbe de référence. Interpolation en log sur un axe log.
- Exports : CSV des courbes cochées sur des X communs, image PNG du graphique.

## Construire l'exécutable

```
build_exe.bat
```

## Où sont les données

| Lancement | Réglages, librairie, journal des erreurs |
|---|---|
| Depuis les sources | `donnees_locales\` (ignoré par git) |
| Depuis l'exécutable | `%APPDATA%\ParamDigitizer\` |
