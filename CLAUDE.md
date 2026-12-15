# ParamDigitizer — contexte pour Claude

Application de bureau Python : numérisation des courbes de fiches techniques de composants
(relevé manuel ou semi-automatique au pinceau, comme WebPlotDigitizer), ajustement de
modèles, export d'une fiche JSON. Destinée à devenir l'assistant de création de composants
(et l'outil de vérification de leurs courbes) d'un logiciel de dimensionnement de
convertisseurs de puissance.

Reprend et remplace le brouillon `..\..\WabDigitizer\brouillon` (WABDigitizerV0.py,
MaskPainter.py, extracteurs) : algorithmes conservés, repères d'image simplifiés.

## Travailler avec l'utilisateur

- Répondre en **français**. Avis francs, formulés avec douceur.
- Ne committer / pousser que sur demande explicite.
- Proposer et discuter l'approche avant un développement important.

## Environnement

- Python 3.11, PyQt6 6.4.2, pyqtgraph 0.13.3, numpy, scipy, pytest (`requirements.txt`) ;
  scikit-image facultatif (méthode « Squelette ») ; pdfminer.six + pypdfium2 facultatifs
  (import PDF), Pillow (rendu, lecture des graduations en image), matplotlib pour ses
  tests. pip du poste : `--use-feature=truststore`
  (sinon erreur de certificat SSL).
- Interpréteur du poste : `..\..\env\Scripts\python.exe`.
- **qtsocle** (dépôt voisin, `pip install -e ..\qtsocle`) : thème, icônes, options,
  démarrage, chemins, exécutable. Ne pas recopier son code ici.
- **formules** (https://github.com/florianmontaut/formules) : modèles ajustés (`model/fit.py`),
  unités des axes (`formules.units`), tables `interp(x; ...)` (`model/export.py`),
  saisie des valeurs de calibration (« 10^-3 »).
- Lancer : `python main.py`. Tests : `python -m pytest tests`. Exécutable : `build_exe.bat`.

## Architecture

- `model/` (sans Qt) :
  - `calibration.py` : `AxisCalibration`, 4 points (X1, X2, Y1, Y2) comme WPD ; affine
    dans l'espace calibré (log10 sur un axe log) : accepte une image tournée.
    Repère orthonormé (option `orthogonal_axes`, par défaut) : 3 clics O, X2, Y2,
    `to_four_points` -> X1 = Y1 = O, X2 à la hauteur de O, Y2 à son abscisse. Une
    calibration est reconnue orthonormée par sa géométrie (`orthogonal`), pas par
    l'option : ses repères (`markers()`) sont alors O, X2, Y2, déplacés sous contrainte
    (`with_markers`) ; une calibration à 4 points garde ses 4 repères.
  - `mask.py` : pinceau (disques numpy), filtre de couleur, couleur dominante.
  - `extraction.py` : fenêtre glissante (WPD), grille de X imposée (pchip / linéaire /
    spline, dans l'espace calibré), squelette + Douglas-Peucker.
  - `fit.py` : ajustement d'une formule formules de x (scipy `curve_fit`), départ par
    moindres carrés linéaires, formule numérique en sortie.
  - `document.py` : `Component` > `Graph` (image, calibration, axes, grille commune,
    `parameters` déclarés) > `Dataset` (points **en pixels**, `values` des paramètres
    variables, condition = note libre, masque et couleur propres, modèle). Anciens champs
    `temperature` / `voltage` des courbes -> paramètres Tj / VDC (ou VCE... lu dans la
    condition) à la lecture (`_migrate_conditions`).
    Fichier `*.pdig.json` (« ParamDigitizer project v1 »), image et masques compressés dedans.
    Image partagée par plusieurs graphiques (même objet numpy : voies d'une capture
    d'oscilloscope) : écrite une fois dans `"images"` du projet, `"image_ref"` dans le
    graphique (`Component.shared_images`), relue en un seul objet ; les autres images
    restent dans leur graphique. Les images ne sont jamais modifiées en place : à garder.
    `Graph.folder` : dossier de l'arborescence ; un projet qui en a est rangé par dossier
    (`MainController.foldered`, clés `FOLDER_PREFIX`, glisser vers un dossier sans effet)
    au lieu des groupes ; un graphique à une seule courbe y est montré par sa courbe,
    directement dans le dossier (`_flat_graphs`, élément de rôle (g, 0), `_fill_curve_item`),
    libellé complet du dossier en infobulle.
  - `export.py` : CSV, grille commune, `interp(...)`, fiche « ParamDigitizer component v1 ».
  - `plecs.py` : description thermique PLECS (XML « SemiconductorLibrary » 1.1). Rôle
    par graphique (`Graph.plecs_role`), Tj / tension par courbe, réglages dans
    `Component.plecs`. Conduction : i(v) (sortie) échangée en v(i), 3e quadrant en
    valeurs absolues ; catégorie JFET exportée en MOSFET (avertissement).
    Étape 4 des fonctions tabulées : `PlecsSettings.sources` (rôle -> fonction,
    `_collect_function` : axes Tj / tension, autres variables par `imposed`
    « VGS = 18 V », `_split_axes`), `rg_tables` + `rg_test` (`rg_law` : rapport
    E(Rg)/E(Rg_test) par température -> `<CustomTables><Table2D>` avec lignes de
    température répétées à ±`TEMPERATURE_HOLD`, `<Variable>` Rgon / Rgoff / Rgrec avec
    DefaultValue, MinValue, MaxValue ; formule `E*lookup('Rgon_table', Rgon, T)`), `kv`
    (`E*(max(v,0)/Vref)^Kv`, table constante en tension). Formule = produit des
    facteurs (`_loss_element(factors)`). PLECS : interpolation et extrapolation
    linéaires (tables et lookup) ; variables de formule v, i, T, E + variables déclarées.
    Exemples de modèles PLECS réels (Infineon, Wolfspeed) : voir la mémoire du projet.
    `read_tables` relit aussi `variables` et `custom` (Table2D). Référence : `tests/plecs_reference_PMF75-120.xml`, fichier fait à
    la main par l'utilisateur, que `test_plecs.py` reproduit. Les XSD de l'ancien dépôt
    (générés depuis ce seul exemple) ne sont pas fiables : non utilisés.
  - `foster.py` : modèle de Foster sur une Zth(t) : grille de τ log (`PER_DECADE`,
    `MARGIN`), R ≥ 0 par `scipy.optimize.nnls` pondéré 1/Zth, grappes de τ consécutifs
    fondues (log pondéré par R), puis fusion de voisins la moins coûteuse jusqu'à
    `terms`, termes < 0,1 % de Rth retirés, affinage `least_squares` borné (gardé s'il
    fait mieux). `FosterFit` (r, tau, `text()` « R\ttau », `rth`), `formula(n)` pour
    le `FitResult` tracé ; `single_pulse(graph)` : nommée single / einzel / unique,
    sinon la plus basse hors rapport cyclique (paramètre D, ou nom « 0.5 »).
    `MainController.fit_foster(terms)` (Export PLECS › « Ajuster Foster sur la Zth »,
    « Termes de Foster ») : graphique choisi s'il est une Zth, sinon le premier ;
    unités s et K/W contrôlées ; `PlecsSettings.foster` hors pile, modèle par
    `change_points`.
  - `library.py` : librairie de composants (dossier, partageable) :
    `<librairie>/<Catégorie>/<Référence>` + `.json` (fiche), `.pdig.json` (projet source),
    `.xml` (PLECS). `scan` (entrées = fichiers de même nom d'un même dossier, métadonnées
    lues sans décoder les images, erreurs et références en double signalées), `target`,
    `conflicts`, `publish`, `remove` (vers `_corbeille/<date>/`, jamais de suppression).
    Repris de CoolingTool (`model/library.py`), en écriture.
  - `sheet.py` : fiche -> `Component` affichable (lecture seule d'une fiche sans projet) :
    image blanche quadrillée (900 × 600) et calibration orthonormée couvrant les données
    (log10 sur un axe log) ; points inaffichables écartés et signalés ; modèles repris.
  - `pdfimport.py` : import d'une datasheet PDF **vectorielle** (pas d'image, pas d'IA).
    `analyse` -> `FoundGraph` (coordonnées PDF, y vers le haut) : page aplatie
    (`flatten`, blocs de dessin parcourus, glyphes dessinés −/Ω remis en texte), cadres
    par composantes connexes de traits H/V (`find_frames`), texte rattaché au cadre le
    plus proche, graduations (`tick_labels`, `fit_axis` lin/log, résidu en points),
    titres d'axes, courbes (`join_fragments` : tracés répétés retirés, bouts raccordés
    seulement là où deux bouts exactement se touchent et sans demi-tour, puis tirets ;
    `drop_duplicates` : courbe couverte par une autre), étiquettes (légende
    par couleur / pointillé / épaisseur, sinon texte le plus proche), légendes de
    figures numérotées (`_match_captions` : toutes dessus ou toutes dessous).
    Les caractères en italique (matrice cisaillée) restent horizontaux ; une espace codée
    en caractère de contrôle (FF300) redevient une espace. `prepare` -> `Draft` :
    `read_identity` (première page), `_build` (image recadrée par pypdfium2 à 200 dpi,
    calibration orthonormée sur les graduations extrêmes, points en pixels), `_interpret`
    (sens par `datasheet` : axes, conditions, plages, type ; Eon / Eoff séparés en deux
    `Graph` sur la même image), `_assign_parts` (module IGBT + diode -> parties, rôles).
    `Draft.component(indices, part, identité)` : un composant par partie, notes
    (description, conditions, avertissements). `to_component` : tous les graphiques,
    sans identité.
    `_build` : pages rendues dans le fil principal (pypdfium2 n'est pas sûr en
    multithread), graphiques en image traités dans `WORKERS` = 4 fils (`_raster_job` ;
    numpy et scipy libèrent le verrou : ~1,8x ; des processus coûteraient ~1,5 s de
    démarrage sous Windows pour peu de gain), résultats dans l'ordre d'origine. Calculs
    d'image vectorisés (`plotimage._longest_runs`, `curvetrace._run_lengths`,
    `_samples`, dilatations par filtre maximum séparable `_dilate`) : IMW120R045M1 de
    11,4 s à 4,4 s, résultats identiques (photo du corpus comparée).
    Graphique en image (J4) : grandes images hors des cadres vectoriels (`_image_frames`)
    -> `FoundGraph(raster=True, x=y=None)`, légendes rattachées comme les autres ;
    `_build` les écarte si `plotimage.find_plot` ne trouve rien, sinon
    `_interpret_raster` (légende, axes par `datasheet.function_axes`, `DraftGraph.plot`,
    calibré sur les valeurs lues s'il y en a, courbes relevées par `curvetrace.trace`,
    nommées par `curvetrace.name_curves`, posées après la calibration pour garder l'ordre
    des polylignes ; famille de valeurs d'un paramètre (`_label_family` : suite régulière
    si les étiquettes sont empilées) attribuée par `datasheet.assign_range` sur un rang
    deux à deux (`_magnitudes`) ; Eon / Eoff séparés, rôles PLECS si calibré).
    `Draft.calibrate(i, x1, x2, y1, y2, log)` : valeurs saisies -> calibration
    orthonormée sur `PlotArea.markers()`. Légendes : `_match_captions` choisit les paires
    de la moins chère à la plus chère (écart vertical + largeur non recouverte) ;
    `reading_order` : rangées puis gauche à droite.
    Saisie manuelle : `Draft.add_zone(page, cadre, partie)` (cadre en points du PDF) ->
    `_vector_zone` (analyse vectorielle réduite aux caractères et tracés de la zone,
    `_analyse_items` sans filtre de cadre de page), sinon `_raster_job` sur la découpe
    à 200 dpi (`render_page`, `crop_image`), sinon graphique de l'image seule (non
    calibré, « Courbe 1 » vide) ; `DraftGraph.manual` ; légende par `zone_caption`
    (légende numérotée `FIGURE` à 110 pt et lignes serrées qui la suivent, sinon lignes
    voisines) ; `Draft.remove` ; `prepare(empty_ok=True)` : brouillon vide (PDF scanné).
    Comparer les `DraftGraph` par identité (`is`) : dataclass dont `__eq__` compare les
    images numpy.
    Corpus de mise au point (fichiers de l'utilisateur, jamais versionnés) : voir la
    mémoire du projet ; `tests/test_pdfimport.py` fabrique ses PDF avec matplotlib.
  - `datasheet.py` : sens d'une datasheet, règles explicites sur le texte (pas de LLM :
    déterministe, hors ligne, testé par `test_datasheet.py` sur des extraits de plusieurs
    fabricants). `identify` (référence, fabricant par liste connue puis nom du fichier,
    catégorie par priorité IGBT > MOSFET > JFET > Thyristor > Diode), `axis`,
    `fix_symbols` (lettre dessinée d'après le symbole d'un axe ou l'unité), `clean`,
    `parameter` / `curve_condition`, `expand_range` (plage ou liste) / `assign_range`
    (ordre du courant moyen), `classify` (`KINDS`), `energy_kind`, `diode_graph`,
    `plecs_role`. `dimension` contourne « pF » (préfixe pico inconnu de formules).
  - `curvetrace.py` : relevé automatique des courbes d'un graphique en image (numpy,
    scipy ; pas d'apprentissage). Encre plus foncée que la grille (`ink_threshold`) ;
    texte retiré (`remove_text` : caractères alignés, dont un de pleine hauteur, sinon
    des tirets) ; épaisseur (`stroke_width` : plus court passage vertical / horizontal
    par pixel) ; traits fins retirés par ouverture (disque, pas carré) ; suivi colonne par
    colonne (`_track` : prédiction par la pente, `linear_sum_assignment`, coût = distance
    au point `_point` pris dans la tache, tache partagée aux croisements, trous des tirets
    franchis), depuis le côté le plus encombré ; parties raides ligne par ligne sur
    l'encre restante, raccordées (`_join`) ; tri : traits de rappel (plus clairs, ou
    droits contre un texte et plus fins), grille, échantillons de légende
    (`LegendEntry`) ; style par la longueur des traits encrés (`dash_length`).
    `name_curves` : légende (appariement par longueur de tirets puis ordre vertical,
    `_match_legend` ; mot de légende orphelin -> dernière courbe libre), étiquettes à
    trait de rappel (`_leader_target` / `_follow` : trait prolongé morceau par morceau
    au-delà des courbes qu'il croise), sinon proximité. `follow(image, clic, tolérance)` :
    outil « Suivre la courbe » (couleur la plus foncée ou vive à 8 px du clic, encre à
    `tolérance` RGB, pas d'une épaisseur avec inertie de direction, trous jusqu'à
    `max_gap`, arrêt à un coude de plus de 60°) -> (polyligne, couleur).
  - `labelread.py` : lecture des petits textes d'une image sans moteur d'OCR : caractères
    (composantes connexes, points de i / j et barres de « = » rattachés ; « . », « - »,
    « = », « ° » par leur forme ; indices par la taille) comparés aux modèles des polices
    (`_templates`), mot confronté au vocabulaire (`NAMES`, « nombre unité »,
    « symbole = nombre unité », unité cohérente avec la lettre du symbole), motifs rangés
    par signature ; jusqu'à deux débris ignorés ; caractère large coupé en deux (« ff »).
    `Vocabulary` (mots attendus, celui des datasheets par défaut) ; polices données par
    l'appelant (`fonts_`), plusieurs modèles par caractère (le plus proche compte) ; texte
    clair sur fond sombre : image inversée.
  - `plotimage.py` : graphique en image : `find_plot` -> `PlotArea` (cadre = traits de
    grille de même étendue, graduations = premières bandes d'encre sous le cadre et à sa
    gauche, découpées en étiquettes, prolongées à gauche sans le titre tourné ;
    `markers()` : O, X2, Y2 sur les graduations extrêmes, recalées sur la grille ; log si
    au moins 3 traits secondaires irréguliers entre deux graduations, traits partiels
    compris, hors courbes noires). Valeurs (`_read_ticks`, sans moteur d'OCR) : chiffres
    comparés aux modèles dessinés par Pillow avec les polices du système (`font_paths`,
    police la plus ressemblante pour tout le graphique ; « . » et « - » par leur forme),
    puis `tick_sequence` : suite linéaire (ou en log10) des positions qui explique le plus
    de graduations (70 % et 3 au moins), extrémités mal lues prises de la suite.
  - `scope.py` (branche `tektronix`) : capture d'écran d'oscilloscope Tektronix (MSO/MDO,
    PNG 1024 × 736) -> `ScopeCapture` (`read_capture`), sans moteur d'OCR. Écran dans le
    cadre orange (`screen_box`) ; grilles 10 × 10 (`find_graticules` : bord haut et ligne
    centrale pleine largeur à 5 divisions, pointillés de confirmation ; deux grilles = zoom,
    la plus haute est numérisée) ; voies par la teinte (`channel_masks`, `HUES`, jaune serré
    contre l'orange du repère ▼) ; panneau (`read_panel` : traits d'encadrés effacés, mots
    lus par labelread avec la police de l'écran `ressources/fonts/tektronix.npz`, relevée
    par `tools/tektronix_font.py`, plusieurs modèles par caractère) ; pastilles du panneau
    (`find_badges`) -> lignes : mesures (« C4 High 11.6a »), échelles (« 200V/div »), zoom
    (« Z1C1 200V 10.0µs −38.0µs 62.0µs », bornes rendues cohérentes par une base de temps
    standard `_standard`), curseurs ; zéros par les pastilles pleines du bord gauche
    (`_zero_badges`), zéro caché sous une autre pastille départagé par la table des mesures
    (`_hidden_zero`, sinon le niveau où le tracé passe le plus de temps) ; t = 0 au repère ▼
    (`_trigger_x`) ou par les bornes du zoom (base de temps `TIMEBASE` cherchée dans les
    mots collés) ; tracés (`_trace`) : par colonne, la tache verticale qui prolonge la
    précédente (écart à toute la tache précédente ; tache lointaine acceptée seulement après
    `STUCK` colonnes et si son morceau d'encre est long : étiquettes et repères écartés),
    médiane + haut / bas de la bande ; étiquettes isolées retirées (`_without_text`),
    curseurs horizontaux et verticaux retirés d'après leurs valeurs lues (`_cursor_rows`)
    et par leur forme (`_without_vertical_cursors`), flèches du niveau de déclenchement au
    bord droit exclues ; contrôle par la table des mesures (`_check`, 3 % de l'écran).
    Police relevée sur 6 captures (la 7e gardée pour la validation). Courbes superposées
    (même niveau, même allure) : laissées à l'utilisateur. `to_component` : un `Graph` par
    voie sur la même image, `channel_calibration` (orthonormée : bords de la grille en
    temps, zéro et 5 divisions en valeur) ; `looks_like_capture` (cadre orange + grille).
    Voies REF / MATH : à faire.
    DPO7000 (TekScope 10.5, même disposition) : ligne centrale souvent cachée par les
    tracés -> grille aussi trouvée par bords haut et bas (10 divisions) ; « m » ajouté à
    la police (`tools/tektronix_font.py --add`, séance DPO de TektroWizard ; il était lu
    « n ») ; borne de droite du zoom tronquée (« -152… ») déduite d'une base de temps
    standard. Réglages GPIB de TektroWizard (`session_state(png)` : « oscilloscope » de sa
    ligne dans le `index.json` du dossier) -> `read_capture(image, state)` /
    `_apply_state` : échelle, unité, nom (`ScopeChannel.label`), zéro (`zero_div`, voie
    agrandie dans le zoom exceptée), base de temps (`t_left` / `t_right`, vue zoomée :
    `zoom`) prioritaires sur l'écran ; `import_scope(state=)`, passé par `open_scope` et
    `add_image_file`. Séance réelle du DPO7054C (non versionnée) : `test_seance_dpo7054`,
    dossier `TEKTRO_SESSION` ou `tests/captures_DPO/2026-12-15_130946`, sinon ignoré.
    `capture_graphs(capture, image, source, choose, labels, prefix, folder)` : graphiques
    d'une capture (une image numpy partagée par ses voies) ; `to_component` s'en sert.
  - `scope_session.py` : séance TektroWizard (option B : un projet pour la séance).
    `read_session(dossier ou fichier)` -> `Session` (index seul : `SessionEntry` numéro,
    chemin, date, origine, réglages ; `channels()` voies affichées : étiquette, unité),
    `read_captures(entrées, progress, cancel)` (`WORKERS` = 4 fils, ordre gardé, erreur
    gardée dans `ReadCapture.error`), `to_component(session, lues, choose, labels)` :
    graphiques « 0002 V_HT », courbe « V_HT », `Graph.folder` = `folder_name`
    (« 0002 · 13:10:30 · man. · zoom 5 ms/div »), notes par capture.
    `MainController.import_session(dossier, numbers, choose, labels, read)`. Séance réelle (9 captures) : 6,6 s, projet de 2,7 Mo.
  - `signals.py` (branche `tektronix`, O5) : calculs entre signaux sur les courbes d'un
    composant (temps en abscisse), moteur de formules (`SignalInterpreter` : `deriv`,
    `integ` (cumulée ou entre t1 et t2), `mean`, `rms`, `pkpk`, `movavg` ; `t` / `time`).
    `component_signals` : « Graphique:Courbe », « Graphique » (une seule courbe),
    « Courbe » (nom unique). Base de temps (GLviewer `model/computed.py`) : le plus fin des
    signaux utilisés sur leur intervalle commun, ou pas propre (`MAX_POINTS`) ; nan hors
    intervalle ; signal plus lent et trous signalés. Unité saisie, sinon déduite
    (`_Analyser` de formules.units ; deriv / integ ÷ / × s, unité nommée : W·s -> J).
    `ComputedCurve` dans `Component.computed` (projet seulement, hors pile) ;
    `evaluate_all` : une voie peut utiliser les voies du dessus par leur nom.
    Courbes de composants : `curve([nom]; x)` ; `CurveTables` (composant ouvert d'abord,
    puis librairie lue au premier besoin par `compare.load_files`), noms par `curve_keys`
    ([Réf], [Réf:Courbe], [Réf:Graphique], [Réf:Graphique:Courbe], sans référence pour le
    composant ouvert) ; premier argument hors des signaux (`_curve_calls`) ; x converti
    vers l'unité de l'axe X (`_curve_inputs`), interpolé par `compare.value_at` (log sur
    un axe log, nan hors plage) ; unité = axe Y. Option `curve([nom]; y; inverse)`
    (identifiant de `CURVE_OPTIONS` en 3e argument, hors des noms) : `inverse` = axes
    échangés, courbe strictement monotone exigée. Paramètres « symbole; valeur » après x
    (`_curve_call` -> `CurveCall`, ordre libre, valeur constante) : un nom désigne une
    liste de courbes (`curve_keys` : [Réf] = toutes, [Réf:Graphique], [Réf:Courbe]),
    `select` garde celle dont les paramètres concordent (`curve_parameters` : « symbole =
    nombre unité » de la condition puis du nom, en SI ; `parameter_key` sans casse ni
    indices, Tvj = Tj), sinon erreur qui liste les valeurs (`_choices`). Valeur absente
    encadrée : `select` récursif sur les deux valeurs voisines puis `blend` (y linéaire
    en paramètre à x fixé, log sur un axe Y log, abscisses des deux courbes sur la plage
    commune ; bilinéaire pour deux paramètres ; note dans les avertissements). Champs
    `Dataset.temperature` / `voltage` (PLECS) non lus : pas dans la fiche. Conditions :
    dans formules 0.2 (comparaisons, and / or / not, `if(c; a; b = nan)`, constante nan),
    rien de propre ici.
  - `parameters.py` : paramètres déclarés d'un graphique (`Parameter` : symbole, unité,
    valeur fixe ou None = variable, valeur par courbe dans `Dataset.values[clé]`, dans
    l'unité déclarée). `parameter_key` (sans casse ni indices, Tvj = Tj), `PAIR` (repris
    par signals), `pairs` (plages « -5 to 18 V » / « … » écartées, signe ohm U+2126 -> Ω).
    `fill_from_names` (`bare_values` : « -2 V » hors paires et plages) : valeur manquante
    du seul paramètre variable de cette dimension, nom puis condition ; appelée par
    `infer` et `MainController._parameters_changed`, n'écrase rien.
    `of(graph, dataset)` / `resolve` : graphique déclaré (`is_declared` : un paramètre, ou
    `Graph.declared` mis par toute modification de la déclaration et par `infer`) = ses
    déclarations seules (un paramètre retiré ne revient pas du texte) ; jamais déclaré :
    condition et nom (anciens projets ; `compare.Curve.declared`, `"declared"` de la
    fiche, aussi pour `plecs.curve_conditions`) ; `declared` -> fiche JSON (`"parameters"` du graphique et des courbes,
    `compare.Curve.parameters`, relus par `sheet`) ; `signals.curve_parameters(curve,
    declared=)` s'en sert, donc tables, `curve()` et `groups.summary` aussi. `infer`
    (« Déduire des courbes », import PDF par `pdfimport._temperatures`) ; `problems`
    (doublon de clé, unité inconnue, valeur manquante) ; `temperature` / `voltage` pour
    PLECS (`plecs.curve_conditions(graph, dataset)`). Libellés : `label_of` (nom +
    `variable_labels`, « VGS = ? » sans valeur, `curve_label` ne répète pas ce que dit le
    nom ; sans déclaration : `legacy_label` « nom (condition) »), `incomplete` (orange
    `MISSING_COLOR` dans l'arborescence, condition en infobulle) ; `compare.Curve.tags` /
    `declared` / `short_label` pour le comparateur. `MainController.next_incomplete(step)`
    (ordre de `tree_layout`, reprise au début) : Tab / Maj+Tab dans l'arborescence
    (`GroupTree.tab_pressed`) et sur le canevas hors calibration / ajout (`key_command`
    « next_incomplete ») ; `actionNextIncomplete` (raccourci affiché seulement).
  - `groups.py` : classement des graphiques : `GROUPS` (conduction, switching, gate,
    thermal, other ; liste fixe pour les futurs modèles), `KIND_GROUPS` (type ->
    groupe), `ROLE_GROUPS` (rôle PLECS -> groupe). `Graph.kind` / `Graph.group` vides =
    automatiques : `kind_of` (`datasheet.classify` sur les axes et le nom), `group_of`.
    L'import PDF écrit le type reconnu (`_assign_parts`, `add_zone`). `summary` :
    « ID(VDS) · VGS : 6, 8, 10 V · Tj = 25 °C » (`parameters` : `signals.curve_parameters`
    des courbes ; un paramètre qui varie = variable du réseau). Fiche JSON : `group`,
    `kind` effectifs (`export.component_dict`), relus par `sheet`.
  - `tables.py` : fonctions tabulées à plusieurs variables (lookup tables PLECS).
    `build(courbes compare.Curve)` ->
    `Table` : axes `TableAxis` (x commun, puis paramètres qui varient, lus par
    `signals.curve_parameters` ; `network` : variable d'un même graphique d'abord, puis
    celles qui varient d'un graphique à l'autre : ID(VDS; VGS; Tj) depuis deux réseaux
    à 25 et 175 °C ; constants dans `fixed`), unités de la première courbe
    (`compare.Frame`), `swap` (x(y), partie croissante gardée), grille de x (`count`
    points de `x_min` à `x_max`, par défaut la plage relevée, sinon `x_values`), courbes
    rééchantillonnées par `compare.value_at` (nan hors relevé ; `_snap` : case à 1e-6 de
    l'étendue d'un bout de courbe posée dessus), combinaisons sans courbe interpolées le long
    d'un axe de paramètre (`_blend_missing`), prolongement `extend` (none / linear /
    constant) ; `origin` par case (relevée, interpolée, prolongée, vide). Évaluation
    multilinéaire (`RegularGridInterpolator`, log10 sur les axes log), `evaluate(x,
    VGS=..)`, `usage()` (appel à écrire) ; `to_dict` / `from_dict` (« ParamDigitizer
    table v1 », nan -> null). Fiche JSON : `export.component_dict(c, tables=True)`
    (fiche écrite et publiée seulement ; `table_dicts` : tables construites + erreurs,
    signalées par `library.publish`) ; `compare.sheet_of(path, tables=)`.
    Formules : `table([F1]; x; symbole; valeur; ...)` (`signals.TableCall`,
    `_table_input` : paramètres rangés par `parameter_key`, valeurs nombres en SI ou
    signaux convertis par `_factor`, erreur qui donne l'appel attendu),
    `CurveTables.find_table` (composant ouvert : nom et Référence:nom, construit au
    premier besoin, `table_errors` ; librairie : « tables » des fiches).
    `Table.locate` / `points` : indices et points d'une courbe source (`swapped`).
    `component_curves(component, graphes)`. `TableDef` (recette : nom, graphiques par
    leur nom, swap, extend, count, x_min / x_max) dans `Component.tables` (projet,
    hors pile, `document._table_def` : import tardif, tables -> compare -> document) ;
    `compatible_graphs` : même type (`groups.kind_of`) et mêmes dimensions. Suite
    prévue : lois d'extrapolation (V, T, Rg) et export PLECS « Lookup table and
    formula ».
  - `pointops.py` : décimer / lisser une partie des points d'une courbe (indices
    sélectionnés, traités par morceaux contigus `runs`). `decimate` -> masque des points
    gardés (1 sur n, Douglas-Peucker perpendiculaire `extraction.simplify_mask`,
    espacement minimal ; en pixels, bouts de chaque morceau gardés) ; `smooth` : Y seuls,
    coordonnées calibrées données par l'appelant, filtre (moyenne, Savitzky-Golay,
    médiane ; fenêtre impaire) calculé sur toute la courbe puis recopié sur la sélection.
    `auto_decimate(component, max_points)` : décimation automatique des imports PDF et
    oscilloscope (`MainController._auto_decimate`, options `import_decimate`,
    `import_max_points` = 500), Douglas-Peucker perpendiculaire à 1 pixel sur les
    courbes de plus de max_points points, hors pile (avant `set_component`).
  - `compare.py` : comparaison entre composants de tous types. Courbes regroupées par
    dimensions physiques (X, Y) de leurs unités (`formules.units`), sinon par noms des
    grandeurs ; `Frame` : unités communes (celles de la première courbe) ; valeurs au
    curseur et écarts, table sur X communs. Lit fiches et projets via
    `export.component_dict` ; la librairie par `library.scan` (une fiche ou un projet par
    composant).
- `view/compare_window.py` + `controller/compare_controller.py` : fenêtre de comparaison
  non modale, enfant de la fenêtre principale, créée une fois (`MainController.open_compare`),
  composant ouvert lu par `weakref.WeakMethod`, réglages partagés (`options`).
- `view/signals_window.py` + `controller/signals_controller.py` : fenêtre « Calculs entre
  signaux » (Ctrl+Shift+M), non modale, créée une fois (`MainController.open_signals`),
  contrôleur principal lu par `weakref.ref` ; interface des voies calculées de loggerFPGA
  (ParameterTree : nom, formule, unité, base de temps, pas, couleur, affichée, état,
  supprimer ; `set_curve` pour les tests) ; axes d'ordonnées multiples (`view/y_axes.py`,
  repris de loggerFPGA `controller/y_axes.py` sans l'alignement des zéros : `AxisScale` =
  ViewBox sous la principale + axe dans une colonne réservée, relation affine avec l'axe
  principal ; modes unit / channel / single / split) ; arbre « Échelle » de l'axe choisi
  (auto, min, max, graduations, grille ; `self.scales` par clé d'axe, session seulement ;
  `set_scale` pour les tests) ; Y libre borné en dézoom (`zoom.limit_y_free`) ; curseur
  commun, valeurs lues ; relue à chaque commande de la pile et à `refresh_all` si visible.
  `MAX_SHOWN` = 8 tracés (signaux cochés + voies affichées, `plotted_count`) : nouveaux
  signaux (`seen`) décochés au-delà, cocher / afficher refusé (`_full`, barre d'état),
  voie ajoutée non affichée ; `shown()` coupé à 8 (projet relu).
- `view/tables_window.py` + `controller/tables_controller.py` : fenêtre « Fonctions
  tabulées » (Ctrl+Shift+L, menu Outils), non modale, créée une fois
  (`MainController.open_tables`), contrôleur principal lu par `weakref.ref`, relue avec
  la fenêtre des calculs (`_refresh_signals`). Liste des fonctions, définition
  (ParameterTree : nom, graphiques proposés = compatibles avec ceux choisis, axes
  échangés, prolongement, points, plage) ; coupe : une courbe par valeur du premier
  paramètre, autres paramètres par listes (`set_slice`, listes gardées pendant leur
  propre signal), points sources en marqueurs, prolongé en tirets ; table de la coupe,
  cases colorées par origine (`CELL_COLORS`), « Copier la table » (`table_text`).
  `add_function(graphs=)`, `set_value` pour les tests. Lecture seule : définition grisée.
- `view/pdf_import_dialog.py` : import d'une datasheet PDF : identité modifiable, partie
  (module), table cochable avec caractéristique et rôle PLECS (liste par ligne, écrit
  dans `Graph.plecs_role`), aperçu et détail ; graphique en image : graduations
  encadrées, extraits, valeurs lues en texte gris (champ vide = valeur lue, saisie =
  remplacement ; `Draft.calibrate` dès que les quatre sont connues). Table remplie par
  `_fill_table` (cases par graphique `checked`, valeurs de graduations `tick_values`,
  clés `id(DraftGraph)`) ; « Saisie manuelle... » -> `view/pdf_zones_dialog.py`
  (`PdfZonesDialog` : pages rendues par `pdfimport.render_page` à 110 dpi, `PageView`
  = QGraphicsView, cadre au bouton gauche, clic droit = zone manuelle retirée, zones
  automatiques grisées, manuelles en bleu ; `result_zones`) -> `apply_zones` (zones
  retirées : `Draft.remove`, nouvelles : `Draft.add_zone`). `choice()` -> arguments de `Draft.component`. `MainController.open_pdf` / `import_pdf` (`choose` : indices sans
  dialogue ; sans écran : graphiques de la partie `part`, la première par défaut) :
  nouveau composant sans fichier, marqué modifié, pile vidée (comme une ouverture).
  Commande grisée sans les paquets.
- `view/scope_import_dialog.py` : import d'une capture Tektronix (voies cochables, nom,
  échelle, unité, base de temps modifiables ; aperçu des tracés lus). `MainController.
  open_scope` / `import_scope(array, nom, choose)` (sans écran : toutes les voies) : nouveau
  composant sans fichier ; `_scope_wanted` : une image ouverte, glissée ou collée reconnue
  comme capture -> question (sans écran : `view.answer`).
- `view/session_import_dialog.py` : import d'une séance TektroWizard
  (`SessionImportDialog(session)`) : captures à cocher (Toutes / Aucune / Déclenchements
  seuls ; illisible décochée), voies communes (`Session.channels`, nom modifiable, unité
  lue à l'écran si absente des réglages), aperçu `scope_import_dialog.draw_capture`
  (partagé avec l'import d'une capture). Lecture par `SessionReader` (QThread autour de
  `scope_session.read_captures`, signal `read(rang, ReadCapture)`, annulée à la
  fermeture) ; « Importer » après la lecture ; `choice()` -> `import_session(numbers,
  choose, labels, read)` (captures déjà lues, pas relues) ; `wait_read()` pour les tests.
  `MainController.open_session` (Ctrl+Shift+E ; sans écran : toute la séance) ; dossier
  ou `index.json` glissé : `_is_session` dans `open_files`.
- `view/library_panel.py` (dock « Librairie » de la fenêtre principale, actions créées
  par `MainWindow`) + `controller/library_controller.py` (lecture, table filtrée et triée,
  sélection). Publier, ouvrir, comparer, supprimer : `MainController` (`publish`,
  `library_*`), questions par `view.ask` (sans écran : `view.answer`, `last_question`).
- `view/detached_window.py` (repris de GLviewer `view/detached_graph_window.py`) : panneau
  détaché dans une vraie fenêtre (enfant de la fenêtre principale, `WA_QuitOnClose`
  faux) ; la croix refuse la fermeture et émet `closed` -> panneau réintégré, fenêtre
  masquée et réutilisée. `MainWindow.detach_preview` / `attach_preview` (le `PlotWidget`
  quitte le partage `center`, horizontal : image à gauche, aperçu à droite, écrans 16/9 ;
  largeurs remises au retour), `detach_library` /
  `attach_library` (panneau sorti du dock, dock masqué, `actionLibraryPanel` grisée ; dock
  sans mode flottant), `attach_all` sur `closing` ; raccourcis partagés
  (`shared_actions`). Pas de mémorisation entre sessions.
- `view/zoom.py` (repris de loggerFPGA `logger_app/ressources/zoom.py`) : limites de zoom
  par `ViewBox.setLimits`, sans quoi un dézoom infini fait planter pyqtgraph. Image :
  `limit_image` (étendue ≤ 4 × sa plus grande dimension, zoom jusqu'à 2 pixels), dans
  `ImageCanvas.set_image`. Courbes : `limit_plot` sur les données tracées (marge d'une
  demi-étendue, log10 sur un axe log), dans `refresh_preview` et le comparateur. Jamais
  de vue sans limite : vue vide = bornes par défaut (`limit_empty`, [0, 1] dézoomable
  11 fois ; canevas sans image comme une image de 1000 pixels), posées dès la création
  des vues (avant tout rafraîchissement).
- Propriétés du graphique : groupe « Paramètres » (`addText`, `sigAddNew` ->
  `MainController.add_graph_parameter` ; sous-groupes `p<i>` Symbole / Unité / Valeur,
  `removable` -> `remove_graph_parameter` ; « Déduire des courbes ») ; courbe : une ligne
  `v:<clé>` par paramètre variable (`_fill_curve_values`). Hors pile (`set_dirty`) ;
  `set_graph_parameter` pour les tests.
- `view/` : `canvas.py` (image en row-major dans une ViewBox à Y inversé : pixels de
  l'image = coordonnées de la vue ; émet pressed / moved / released en pixels),
  `main_window.py`, `properties.py` (groupes du ParameterTree), `dialogs.py`.
- `controller/main_controller.py` : modes du canevas, calibration, édition, extraction,
  modèle, fichiers, exports. `split_points` : points de la courbe dans son masque ->
  nouvelle courbe (macro de la pile : points, masque effacé, insertion). `merge_curves` :
  courbes sélectionnées d'un même graphique (arborescence en sélection multiple) -> la
  première, morceaux reliés par `extraction.chain`, masques réunis (macro).
  Arborescence groupes > graphiques > courbes (`view/group_tree.py` : `GroupTree`,
  `ROLE` = (g, d) ou None pour un dossier, `GROUP_ROLE` = clé du groupe ; un graphique
  glissé sur un autre groupe -> `graph_dropped` -> `move_graph`, propriété hors pile,
  modèle Qt jamais déplacé par le glisser) ; `tree_layout`, `tree_item(g)`
  (`_graph_items`), signature de structure `_tree_signature` ; propriétés du graphique
  Type / Groupe / Variables (rafraîchies après un changement d'axes, `_loading`).
  `rebuild_tree` : met à jour sur place quand la structure est la même (pas de saut) ;
  ne remet la sélection que si l'élément courant n'est pas le bon (sinon Ctrl+clic, où
  Qt change l'élément courant avant d'inverser sa sélection, serait défait).
  Sélection par zone : `ImageCanvas.area_selected` (Ctrl + glisser, filtre de la scène,
  tous les modes sauf calibration ; Maj : ajout) -> `select_area` ; `point_selection`
  (tuple d'indices, vidé à chaque changement de courbe / de points) ; table en lignes
  multiples (`table_selection_changed`, `_select_rows` par `QItemSelection` : `selectRow`
  lirait Ctrl / Maj enfoncés). `PointsCommand` : sélection avant / après = indice ou tuple.
  `delete_points`, `decimate_points`, `filter_points` (pour les tests),
  `_open_point_tool` (`view/points_dialog.py`, aperçu `canvas.set_preview`, réglages
  `point_tools` de la session ; pas de dialogue sans écran). Clic droit sur l'image
  (`GraphicsScene.sigMouseClicked` : clic sans glisser, le glisser droit reste au zoom) ->
  `ImageCanvas.context_menu` -> `canvas_context_menu` : `MainWindow.pointsMenu` (le menu
  de la barre) si une courbe ou des points sont choisis. Table : menu contextuel
  (`MainWindow.tableMenu`, `table_context_menu`) « Sélectionner tout » / « Copier la
  sélection » (`copy_selection`, `selected_rows`), aussi Ctrl+A / Ctrl+C dans la table.
  `follow_curve` (mode `Mode.FOLLOW`, touche F) : remplace les points de la courbe choisie,
  ou les complète bout à bout (Maj, `extraction.chain`) ; couleur de la courbe retenue.
- `controller/commands.py` : annuler / refaire (`QUndoStack` du contrôleur, mécanisme de
  GLviewer, sans son code). Commandes par instantanés avant / après, objets désignés par
  référence : `PointsCommand` (points + modèle ; flèches fusionnées par `mergeWith`),
  `CalibrationCommand`, `MaskCommand` (zone modifiée seulement), `InsertCommand`
  (courbes, graphiques). Une action déjà faite à l'écran (glisser, pinceau) est poussée
  au relâchement. Les propriétés (noms, unités, réglages) restent hors de la pile :
  `set_dirty()` ; l'étoile du titre = hors pile ou pile non propre.
- `tests/` : `test_model.py` (calculs), `test_plecs.py`, `test_compare.py`, `test_zoom.py`,
  `test_library.py`, `test_groups.py`, `test_pdfimport.py`, `test_datasheet.py`, `test_plotimage.py`,
  `test_curvetrace.py` (relevé, légende, lecture des mots), `test_pointops.py`, `test_scope.py` (capture
  Tektronix synthétique, texte du panneau donné), `test_scope_session.py` (séance
  TektroWizard synthétique, fenêtre d'import sans écran), `test_signals.py` (calculs entre signaux), `test_tables.py` (fonctions tabulées), `test_parameters.py` (paramètres déclarés), `test_foster.py` (modèle de Foster),
  `test_gui.py`
  (contrôleurs sans écran).

## Documentation

- `README.md` : référence des commandes (à tenir à jour à chaque fonction).
- `docs/guide.md` : guide d'utilisation, démarches pas à pas (premier chapitre : modèle
  thermique PLECS depuis une datasheet). Mettre à jour la démarche touchée par un
  changement ; nouveaux chapitres listés « À venir » dans son sommaire.

## Choix de conception à respecter

- Repère unique : x = colonne, y = ligne (vers le bas), pixels de l'image. Pas de
  rot90 / flip / swapaxes (source d'erreurs du brouillon).
- Points gardés en pixels : une nouvelle calibration recalcule tout. Les valeurs
  physiques sont écrites en plus dans les fichiers, pour les lecteurs sans calibration.
- Données de l'utilisateur dans le dossier donné par `qtsocle.paths.user_data_dir`.
- Fermeture : destruction ordonnée par `qtsocle.app.run`, modèles Qt parentés à leurs
  vues, slots en méthodes liées ; `view.close_guard` est une `weakref.WeakMethod`.
- Toute modification des points, de la calibration, du masque ou de la structure passe
  par une commande de la pile (`MainController.push`, `change_points`).
- Lecture seule (`MainController.read_only`, fiche ouverte par `open_sheet`, aussi via
  `load_project` qui reconnaît le format) : `_apply_read_only` désactive les actions de
  modification, les propriétés et l'édition de la table ; chaque point d'entrée qui
  modifie appelle `_editable()`. Rien ne passe par la pile, rien ne marque le projet
  modifié (la visibilité des courbes reste libre). `current_sheet` rend None : le
  comparateur lit déjà la fiche dans la librairie.
- Librairie : le projet ouvert devient celui de la librairie à la publication s'il
  n'avait pas de fichier ou s'il en venait déjà (republier = mise à jour en place, sans
  question) ; une autre entrée de même référence n'est remplacée qu'après confirmation,
  et part à la corbeille. Les exports isolés (fiche, PLECS) ne vont plus dans la librairie.
- Tests d'interface : `dispose(ctrl)` en fin de test ; les boîtes de dialogue ne s'ouvrent
  pas sans écran (`finish_calibration`), les tests appellent `apply_calibration`.

## Non fait / pistes

- Comparaison : grandeurs dérivées (pertes P = v·i, mise en parallèle de n composants).
- Lecture seule : pas de conversion d'une fiche en projet (il faudrait l'image d'origine).
- Librairie : librairie livrée avec
  l'exécutable ; suivi des changements du dossier partagé (bouton Actualiser seulement) ;
  vidage de la corbeille (à la main). Jamais essayée sur un vrai partage réseau.

- Export PLECS : jamais importé dans PLECS lui-même ; classes « IGBT with Diode » /
  « MOSFET with Diode », modèle de Cauer.

- Import PDF (J0 à J4 faits) : graphiques en image : graduations en exposant (10^n) non
  lues ; étiquettes à trait de rappel d'un réseau dense mal suivies (d'où l'attribution
  par l'ordre du courant) ; légendes à trait de rappel (Fig. 5 IMW) ; courbes qui se
  touchent longtemps (réseau de sortie près de l'origine) ou
  presque superposées (temps de commutation) mal séparées (à reprendre par « Suivre la
  courbe ») ; analyse d'un PDF à 20 graphiques en image ~4,4 s (pdfminer ~1 s, le
  reste dans les fils) ; unités des
  axes devinées seulement pour V, A, °C, W. Faible sur
  les datasheets anciennes tout en noir (FF300R12KT4 : pointillés tiret par tiret,
  légendes sans numéro, Ω de la police Symbol lu « W ») ; caractères sans Unicode
  (« ¤ ») ; conduction sur un réseau de courbes selon VGS (choisir la tension de grille) ;
  plages « VGS = −5 … 18 V » sans pas (ST). formules : préfixe pico (« pF »).
- Détection automatique des axes d'une image (raster) : piste dans le brouillon
  `test_qpaint.py`.
- Loupe de pointage (WPD), courbes non fonctionnelles (hystérésis) : l'extraction trie par X.
- Intégration au logiciel de dimensionnement : par la fiche JSON (aucun import de code).
  Les paquets `model` / `view` / `controller` ont des noms génériques : à renommer
  (`paramdigitizer.model`...) si l'application doit être importée comme module.
