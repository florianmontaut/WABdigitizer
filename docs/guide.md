# Guide d'utilisation de ParamDigitizer

Ce guide décrit des **démarches complètes**, pas à pas. Le [README](../README.md) reste la
référence de chaque commande (raccourcis, options, formats).

## Sommaire

1. [Créer le modèle thermique PLECS d'un composant à partir de sa datasheet](#1-créer-le-modèle-thermique-plecs-dun-composant-à-partir-de-sa-datasheet)
2. [Compléter un import PDF](#2-compléter-un-import-pdf)
3. [Publier et comparer des composants](#3-publier-et-comparer-des-composants)

À venir : relever une courbe à la main (image ou capture), numériser une séance
d'oscilloscope prise avec TektroWizard, calculs entre signaux sur une capture
d'oscilloscope.

---

## 1. Créer le modèle thermique PLECS d'un composant à partir de sa datasheet

### Ce que PLECS attend

Un composant PLECS (XML « SemiconductorLibrary ») réunit quatre éléments. Chacun vient
d'un graphique de la datasheet :

| Élément PLECS | Grandeur | Graphique de la datasheet |
|---|---|---|
| Conduction | chute de tension v(i, T) | caractéristique de sortie ID(VDS) ou IC(VCE), ou VF(IF) d'une diode |
| Fermeture | énergie Eon(i, v, T) | Eon = f(ID) ou f(IC) |
| Ouverture | énergie Eoff(i, v, T), ou Err pour une diode | Eoff = f(ID), Erec = f(IF) |
| Modèle thermique | réseau de Foster R, τ | impédance thermique ZthJC(tp), courbe « single pulse » |

Il faut donc obtenir ces graphiques **calibrés**, avec leurs **paramètres** (Tj, tension
de commutation) déclarés, puis dire à l'export lequel sert à quoi.

### Étape 1 : importer la datasheet

Fichier › **Importer une datasheet PDF...** (`Ctrl+Shift+O`, ou glisser-déposer le PDF).

Dans la fenêtre d'import :
- vérifier la **référence**, le **fabricant** et la **catégorie** (IGBT, MOSFET, Diode… :
  elle fixe la classe PLECS) ;
- pour un module IGBT + diode, choisir la **partie** : il faut un import par partie, donc
  deux composants ;
- cocher les graphiques utiles. Au minimum : la sortie, les énergies et la Zth ;
- regarder la colonne **Rôle PLECS** : l'import la propose pour les graphiques qu'il
  reconnaît (sortie à une température, Eon(i), Eoff(i)). On peut la changer dans la
  liste.

Un graphique non trouvé automatiquement s'ajoute par **Saisie manuelle...** : tracer un
cadre autour de lui sur la page.

### Étape 2 : vérifier le composant importé

Dans la fenêtre principale :
1. Parcourir l'arborescence. Les courbes en **orange** ont une valeur de paramètre
   manquante. **Tab** passe à la suivante, et la barre d'état dit ce qui manque.
2. Pour chaque graphique utile, ouvrir les propriétés du graphique et vérifier :
   - les **axes** (grandeur, unité) ;
   - les **Paramètres** : Tj (°C) et, pour les énergies, la tension de commutation (VDS,
     VCE, VDD…) ; « Déduire des courbes » les déclare d'après les noms et conditions ;
   - le **Rôle PLECS**.
3. Comparer les courbes relevées à l'image. Si une courbe est mal suivie, la reprendre
   avec **Suivre la courbe** (`F`), le pinceau, Séparer ou Fusionner.

### Étape 3 : le modèle thermique (Foster)

1. Vérifier que le graphique de Zth a le type **Impédance thermique** (propriétés du
   graphique › Type). Ses axes doivent être un **temps** (s, ms…) et des **K/W**.
2. Dans les propriétés du **composant** › **Export PLECS**, régler **Termes de Foster**
   (4 par défaut ; 3 à 5 suffisent presque toujours).
3. Cliquer **Ajuster Foster sur la Zth**.

Ce qui se passe :
- la courbe « single pulse » (ou einzel, unique) est prise. Sans elle, c'est la plus basse.
  Les courbes à rapport cyclique (D = 0,5, « 0.2 »…) sont **écartées** : elles ne
  décrivent pas la réponse à un échelon ;
- la Zth est approchée par Σ Rk·(1 − exp(−t/τk)), avec des R positifs. Les détails de la
  méthode sont dans le README (Export PLECS) ;
- les lignes « R tau » remplissent **Modèle thermique Foster** ;
- le modèle est tracé en pointillés sur la courbe. `Ctrl+Z` l'annule ;
- la barre d'état donne **Rth** (somme des R) et l'**écart maximal**.

À contrôler : Rth doit être proche de la RthJC du tableau des caractéristiques
thermiques de la datasheet. L'écart maximal doit rester de l'ordre du pour cent ;
au-delà, ajouter un terme ou reprendre le relevé de la courbe.

Les lignes « R tau » peuvent aussi être saisies ou collées depuis Excel (une ligne par
terme, K/W puis s), par exemple quand le fabricant donne le réseau de Foster dans un
tableau.

### Étape 4 : les pertes en conduction

Deux cas.

**La datasheet donne une courbe par température** (sortie à VGS = 18 V, à 25 °C et
175 °C, sur un ou plusieurs graphiques) : donner le rôle **Conduction** à ces
graphiques. Les axes i(v) sont échangés à l'export.

**La datasheet donne un réseau selon VGS par température** (cas courant des MOSFET SiC) :
1. Outils › **Fonctions tabulées...** (`Ctrl+Shift+L`), **Nouvelle fonction** depuis le
   graphique de sortie à 25 °C. Les graphiques de mêmes grandeurs (175 °C…) sont repris.
2. Cocher **axes échangés** pour obtenir VDS(ID; VGS; Tj).
3. Si besoin, régler un **prolongement** linéaire pour couvrir tout l'axe de courant.
4. Dans Export PLECS › **Sources**, mettre **Source conduction** sur cette fonction (F1).
5. Dans **Paramètres imposés**, écrire la tension de commande utilisée : `VGS = 18 V`.
   Une valeur entre deux courbes est interpolée.

Tj devient l'axe des températures de la table PLECS.

### Étape 5 : les pertes de commutation

**Cas simple** : graphiques Eon(i) et Eoff(i), une courbe par température, avec la
tension de commutation déclarée (VDS = 400 V). Leur donner les rôles **Fermeture** et
**Ouverture**. Une diode prend le rôle Ouverture pour son Err(i).

Avec **une seule tension** de test, PLECS fait varier l'énergie avec la tension :
- par défaut, la **Ligne 0 V** ajoute une énergie nulle à 0 V. L'énergie est alors
  proportionnelle à v ;
- sinon, **Exposant Kv** donne `E·(v/Vref)^Kv`.

**Résistance de grille** : si la datasheet donne E = f(RG) :
1. créer une fonction tabulée E(RG; Tj) depuis ce graphique ;
2. dans Export PLECS › **Loi en Rg**, choisir **E(RG) fermeture** / **ouverture** ;
3. vérifier **Rg de test**, la résistance des graphiques E(i). Vide, elle est lue dans
   leurs paramètres (« RG = 2,5 Ω »).

PLECS reçoit une variable Rgon / Rgoff réglable dans le composant. L'énergie y est
multipliée par le rapport E(Rg)/E(Rg de test).

**Tables par fonction tabulée** : comme pour la conduction, **Source fermeture** /
**ouverture** acceptent une fonction E(ID; Tj; VDS). Ses autres variables passent par
les Paramètres imposés.

### Étape 6 : exporter

- Export PLECS › **Exporter pour PLECS**, ou Fichier › Exporter › **Composant pour PLECS
  (XML)...** : un fichier isolé ;
- ou **Publier dans la librairie** (`Ctrl+Shift+P`) : fiche JSON, projet et XML PLECS
  rangés ensemble.

L'export affiche ses **avertissements**. Ils sont à lire : rôle manquant (« pas de
graphique Eon »), prolongement au-delà de la plage relevée, modèle thermique vide.

Réglages utiles du groupe Export PLECS :
- **Axe de courant** : vide pour un axe automatique, ou des valeurs « 0 10 20 … » ;
- **Point (0, 0)** : énergie et chute de tension nulles à courant nul ;
- **Facteur de sécurité Csecu** : variable de PLECS qui multiplie toutes les pertes.

### Exemple : MOSFET SiC Infineon IMT40R045M2H

Voici ce que donne la démarche sur cette datasheet (400 V, CoolSiC G2) :

| Étape | Résultat |
|---|---|
| Import | 24 graphiques, catégorie MOSFET. La Zth (Diagram 12) est reconnue, avec ses courbes « single pulse » et D = 0,01 … 0,5 |
| Foster, 4 termes | Rth = 0,998 K/W (datasheet : RthJC = 1 K/W max), écart max 0,8 % |
| Conduction | Diagrams 5 et 6 : ID(VDS) pour VGS = 8 … 20 V à 25 °C et 175 °C. Fonction F1, axes échangés, `VGS = 18 V` imposé |
| Commutation | Diagrams 21 à 24 : Eon et Eoff en fonction de RG,ext pour ID = 4, 10, 19 A, à VDD = 200 V et 320 V. **Pas utilisable pour l'instant** (voir ci-dessous) |
| Export | ConductionLoss + ThermalModel. Avertissements : pas de Eon, pas de Eoff |

Réseau de Foster obtenu :

| R (K/W) | τ (s) |
|---|---|
| 0,0437 | 5,0 µs |
| 0,2133 | 104 µs |
| 0,3857 | 787 µs |
| 0,3556 | 8,39 ms |

### Limites connues

- **Énergies données seulement en fonction de RG**, pour quelques courants (fréquent chez
  Infineon en discret) : l'export attend une fonction dont la première variable est le
  courant. Ces graphiques ne donnent donc encore ni Eon(i) ni Eoff(i).
- Le XML est au format SemiconductorLibrary 1.1. Il n'a pas encore été importé dans
  PLECS lui-même : à vérifier à la première utilisation.
- Classes « IGBT with Diode » / « MOSFET with Diode » et modèle de Cauer : pas encore.

### Liste de contrôle

- [ ] Catégorie du composant renseignée
- [ ] Zth : type Impédance thermique, axes en s et K/W, Foster ajusté, Rth ≈ RthJC
- [ ] Conduction : rôle ou source, Tj déclarée sur chaque courbe
- [ ] Eon / Eoff (Err) : rôles ou sources, Tj et tension de commutation déclarées
- [ ] Rg de test connue si une loi en Rg est utilisée
- [ ] Avertissements de l'export lus

---

## 2. Compléter un import PDF

L'import d'une datasheet fait l'essentiel du travail, mais pas tout. Ce chapitre dit où
regarder et comment corriger, dans l'ordre où les problèmes se présentent.

### Ce que l'import fait bien, et moins bien

| Fiable | À vérifier |
|---|---|
| Datasheets **vectorielles** récentes : cadres, graduations, calibration, courbes aux sommets exacts | Graphiques **en image** (Excel collé) : courbes qui se touchent ou se superposent |
| Courbes nommées par une **légende** ou une étiquette posée près d'elles | Valeurs attribuées « dans l'ordre du courant » à des courbes sans étiquette |
| Conditions écrites dans la légende de la figure (« Tj = 25 °C ») | Conditions absentes du graphique, écrites seulement dans le texte de la page |
| Unités V, A, °C, W | Autres unités des graphiques en image (µJ, pF, K/W…) |

Datasheets **anciennes tout en noir**, avec des pointillés dessinés tiret par tiret
(FF300R12KT4) : la calibration est juste, mais courbes et étiquettes sont à reprendre.
PDF **scanné** : rien n'est lu automatiquement, tout passe par la saisie manuelle.

### Étape 1 : dans la fenêtre d'import, avant de valider

1. **Identité** : référence, fabricant, catégorie. Module IGBT + diode : choisir la
   partie (un import par partie).
2. **Graphiques** : parcourir la table. Chaque ligne montre son aperçu (courbes lues
   par-dessus l'image) et ses avertissements. Décocher ce qui ne sert pas (dessins du
   boîtier, graphiques hors sujet).
3. **Graphiques en image** : leurs graduations extrêmes sont encadrées, avec la valeur
   lue en gris. Si une valeur est fausse, la saisir : elle remplace la lecture et le
   graphique est recalibré aussitôt. Un champ vide garde la valeur lue.
4. **Graphique manquant** : bouton **Saisie manuelle...**.
   - Les pages défilent (boutons, ou touches Page préc. / Page suiv.) ; `Ctrl` + molette
     zoome.
   - Tracer un **cadre** autour du graphique, **graduations comprises**.
   - Les zones déjà importées sont grisées, les nouvelles en bleu. Clic droit sur une
     zone bleue : la retirer.
   - À la validation, la zone est lue comme un graphique vectoriel, sinon comme une
     image, sinon elle arrive avec l'image seule, à calibrer à la main (étape 2).
5. **Rôle PLECS** : si le composant est destiné à PLECS, le choisir dès maintenant dans
   la table (voir le chapitre 1).

Les courbes de plus de 500 points sont simplifiées à l'import (Douglas-Peucker à
1 pixel, sans écart visible) : Options › Numérisation pour régler ou désactiver.

### Étape 2 : la calibration

À contrôler sur chaque graphique : un point relevé sur une ligne de grille doit tomber
sur la bonne valeur dans l'aperçu à droite de l'image.

- **Graphique non calibré** (propriété Calibration « non calibré ») : touche `C`, cliquer
  l'origine **O**, puis **X2** et **Y2** sur les graduations les plus éloignées, saisir les
  valeurs (cocher log pour un axe logarithmique).
- **Valeur de graduation fausse** : propriétés du graphique › **Modifier les valeurs des
  axes** : on corrige les nombres sans recliquer.
- **Repère mal placé** : touche `C`, cliquer le repère, puis le glisser ou le déplacer aux
  flèches (Maj ×10, Ctrl ×0,1).

Les points sont gardés en pixels : toute nouvelle calibration recalcule les valeurs, rien
n'est à relever de nouveau.

### Étape 3 : les courbes

Choisir la courbe dans l'arborescence, puis selon le problème :

| Problème | Correction |
|---|---|
| Courbe mal suivie, ou suivie sur sa voisine | **Suivre la courbe** (`F`) : un clic sur la bonne courbe remplace ses points |
| Courbe incomplète (flanc vertical d'une SOA, fin manquante) | `F`, puis **Maj+clic** sur la partie manquante : le morceau s'ajoute bout à bout |
| Courbe absente | **Nouvelle courbe** (`Ctrl+K`), puis `F` et un clic sur elle |
| Deux courbes relevées comme une seule (dents de scie) | Pinceau (`B`) sur les points de l'une, puis **Séparer les points du masque** (`Ctrl+Shift+X`) |
| Une courbe en plusieurs morceaux | Ctrl+clic sur les morceaux dans l'arborescence, puis **Fusionner les courbes** (`Ctrl+Shift+J`) |
| Points parasites (texte, trait de rappel, grille) | `Ctrl` + glisser autour d'eux sur l'image, puis `Suppr` |
| Courbe bruitée ou en marches | Sélectionner la partie, puis **Lisser / filtrer** (`Ctrl+Shift+F`) |
| Trop de points | **Décimer** (`Ctrl+Shift+D`) |
| Rien ne marche (courbes très serrées) | Mode ajout (`A`) : un clic par point |

Chaque correction s'annule par `Ctrl+Z`.

**Suivre la courbe** marche sur toute image : il traverse les croisements, franchit les
trous des tirets et s'arrête aux coudes marqués. Cliquer **sur le trait**, loin d'un
croisement, donne le meilleur départ.

### Étape 4 : noms et paramètres

C'est l'étape qui rend les courbes utilisables (fonctions tabulées, `curve()`, PLECS).

1. Les courbes **en orange** dans l'arborescence ont une valeur de paramètre manquante.
   **Tab** passe à la suivante (Maj+Tab : la précédente), et la barre d'état dit ce qui
   manque.
2. Propriétés du graphique › **Paramètres** :
   - l'import déclare ce qu'il a lu (VGS variable, Tj = 25 °C…) ;
   - **Ajouter un paramètre** pour ce qui manque. Valeur remplie : commune à toutes les
     courbes ; valeur vide : une valeur par courbe ;
   - **Déduire des courbes** relit les noms et les conditions ;
   - clic droit sur un paramètre en trop pour le retirer (il ne revient pas).
3. Propriétés de la courbe : saisir la valeur de chaque paramètre variable (« VGS (V) »).
   Une courbe nommée par sa seule valeur (« -2 V ») la reçoit d'elle-même, si un seul
   paramètre variable a cette dimension.
4. Une **plage** lue dans la figure (« VGS = -5 to 18 V ») n'est jamais une valeur : si
   l'import l'a gardée dans la condition, il suffit de déclarer les vraies valeurs.

Les valeurs attribuées « dans l'ordre du courant » (réseaux sans étiquette) sont à
vérifier contre la figure : la courbe du plus fort courant reçoit la plus forte tension
de grille.

### Étape 5 : axes, type et groupe

- **Grandeur et unité** de chaque axe : propriétés du graphique. Sur un graphique en
  image, seules V, A, °C et W sont devinées ; corriger µJ, mJ, pF, K/W, s…
- **Type** et **Groupe** : proposés d'après les axes. Un graphique mal classé se glisse
  sur le bon groupe dans l'arborescence, ou se règle dans les listes.
- **Énergies** : un graphique Eon + Eoff de la datasheet arrive en deux graphiques sur la
  même image, un par énergie. Vérifier que chaque courbe est dans le bon.

### Étape 6 : enregistrer, publier

- **Enregistrer** (`Ctrl+S`) : projet `*.pdig.json`, images et calibrations comprises.
- **Publier dans la librairie** (`Ctrl+Shift+P`) : fiche JSON, projet et XML PLECS.
  Une correction ultérieure se republie sans question.
- La datasheet elle-même n'est pas gardée : noter sa révision dans les **Notes** du
  composant si besoin (l'import y écrit déjà ses avertissements).

### Liste de contrôle

- [ ] Identité et catégorie justes
- [ ] Graphiques utiles tous présents (saisie manuelle pour les autres)
- [ ] Chaque graphique calibré, contrôlé sur une ligne de grille
- [ ] Courbes complètes, sans morceau de la voisine ni point parasite
- [ ] Plus aucune courbe en orange (Tab)
- [ ] Unités des axes justes, en particulier sur les graphiques en image
- [ ] Projet enregistré ou publié

---

## 3. Publier et comparer des composants

La **librairie** est un dossier où chaque composant terminé est rangé avec sa fiche, son
projet source et sa description PLECS. Le **comparateur** superpose les courbes de
plusieurs composants pour les choisir ou les vérifier.

### Étape 1 : choisir le dossier de la librairie

Édition › **Options...** › Général › **Répertoire de la librairie**.

- Un dossier local pour un usage personnel.
- Un **partage réseau** pour une librairie commune à l'équipe : chacun publie et lit au
  même endroit. (Pas encore essayé sur un vrai partage réseau : à vérifier.)

Le panneau **Librairie** s'affiche sous la fenêtre (`Ctrl+L` pour le montrer ou le
masquer ; Affichage › **Détacher la librairie** pour l'avoir dans sa propre fenêtre).

### Étape 2 : publier un composant

Avant de publier :
- une **référence** (ou à défaut un nom) est obligatoire ;
- la **catégorie** range le composant dans son dossier (sans catégorie : « Sans
  catégorie ») ;
- au moins une courbe doit être relevée sur un graphique calibré.

Puis **Publier dans la librairie** (`Ctrl+Shift+P`, menu Librairie). Trois fichiers sont
écrits :

```
<librairie>/<Catégorie>/<Référence>.json        fiche, lue par le logiciel de dimensionnement
<librairie>/<Catégorie>/<Référence>.pdig.json   projet source : images, calibrations, masques
<librairie>/<Catégorie>/<Référence>.xml         description PLECS, si un graphique a un rôle PLECS
```

La fiche contient les valeurs physiques, les unités, les paramètres déclarés, les
modèles ajustés et les fonctions tabulées, mais pas les images. Une fonction tabulée
qui ne se construit pas, ou un export PLECS incomplet, est signalé à la publication.

**Republier** : le projet publié devient celui de la librairie. Après une correction,
publier de nouveau met l'entrée à jour **sans question** ; changer la catégorie la
déplace dans le bon dossier.

**Même référence déjà présente** (publiée par un collègue, ou depuis un autre projet) :
l'application demande confirmation. L'ancienne entrée n'est jamais effacée : ses fichiers
partent dans `<librairie>/_corbeille/<date>/`.

### Étape 3 : retrouver un composant

Dans le panneau Librairie :
- le **filtre** cherche dans toutes les colonnes (référence, fabricant, catégorie…) ; un
  clic sur un en-tête trie ;
- **double-clic** (ou **Ouvrir le projet**) : le projet source s'ouvre, pour vérifier ou
  corriger un relevé ;
- une entrée **en gris** n'a qu'une fiche, sans projet : elle s'ouvre en **lecture seule**
  (courbes et modèles redessinés sur fond quadrillé, sans l'image d'origine ; table,
  aperçu, exports CSV et comparaison disponibles) ;
- **Afficher dans l'explorateur**, **Mettre à la corbeille** (jamais de suppression
  définitive : la corbeille se vide à la main) ;
- **Actualiser** relit le dossier : nécessaire pour voir ce qu'un collègue vient de
  publier.

Les fichiers rangés à la main dans le dossier sont lus aussi. Un fichier illisible ou une
référence en double est signalé sous la table (détail en infobulle).

### Étape 4 : comparer

Outils › **Comparer des composants...** (`Ctrl+Shift+K`), ou depuis la librairie :
sélectionner plusieurs composants (Ctrl+clic, Maj+clic) puis **Comparer**.

1. **Composants lus** : toute la librairie, le composant ouvert (même non publié), et
   les fichiers ajoutés par **Ajouter des fichiers...** (projets ou fiches hors
   librairie).
2. **Caractéristique** : choisir ce qu'on compare. Les courbes sont regroupées par
   **dimensions physiques** de leurs axes, quel que soit le type de composant : VCE(IC)
   d'un IGBT, VDS(ID) d'un MOSFET et VF(IF) d'une diode sont toutes « tension en fonction
   d'un courant ». Depuis la librairie, la caractéristique la plus partagée est choisie.
3. **Cocher** les courbes voulues. Le filtre aide (composant, catégorie, condition) ;
   **Tout décocher** repart de zéro. Les unités sont converties vers celles de la
   première courbe cochée (mJ et µJ, kA et A…).
4. **X log** / **Y log** selon la représentation de la datasheet.
5. **Curseur** : glisser la ligne verticale, ou saisir **Curseur X =**. La table donne la
   valeur de chaque courbe à ce X, et l'**écart** absolu et en % à la **courbe de
   référence** choisie.
6. **Exporter (CSV)...** : les courbes cochées sur des X communs, pour Excel ;
   **Exporter l'image...** : le graphique en PNG.

**Recharger** relit la librairie et le composant ouvert. La fenêtre reste ouverte à
côté de la numérisation : on peut corriger une courbe puis recharger pour voir la
comparaison à jour.

### Exemples d'usage

| Question | Caractéristique | Curseur |
|---|---|---|
| Quel MOSFET chute le moins à 40 A ? | tension en fonction d'un courant (courbes de sortie à la même Tj) | X = 40 A, référence = le composant actuel |
| Ce relevé est-il cohérent avec la révision précédente de la datasheet ? | celle du graphique relevé | écart % le long de la courbe |
| Énergies de deux technologies à même courant | énergie en fonction d'un courant | X = courant de travail |

Pour aller plus loin, une courbe de la librairie s'utilise aussi dans une formule :
`curve([Référence:Courbe]; x)` dans les calculs entre signaux (voir le README).

### Liste de contrôle

- [ ] Répertoire de la librairie réglé (partagé si besoin)
- [ ] Référence et catégorie renseignées avant de publier
- [ ] Avertissements de la publication lus (tables, PLECS)
- [ ] Remplacement d'une autre entrée : confirmé en connaissance de cause
- [ ] Dans le comparateur : caractéristique, conditions (Tj…) et unités des courbes
  cochées cohérentes
