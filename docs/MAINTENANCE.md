# All-Download — plan de durabilité et de récupération

## Suivi hebdomadaire

Chaque lundi à 07 h 17 UTC, le [contrôle des dépendances](https://github.com/anderson76389/All-Download/actions/workflows/monitor-upstreams.yml)
vérifie dans les métadonnées GitHub que les fichiers attendus de yt-dlp, FFmpeg,
TwitchDownloader et Deno sont publiés et non vides. Il vérifie aussi la présence
de l’empreinte SHA-256 de Deno. En cas d’échec, le résumé indique la source
à examiner. Ce contrôle en lecture seule laisse les versions installées intactes.

Pour vérifier un incident de téléchargement, lancer les
[essais YouTube et Twitch](https://github.com/anderson76389/All-Download/actions/workflows/test-youtube-twitch-all-platforms.yml)
et consulter le résultat par lien. Un accès bloqué reste non concluant.
Reproduire le défaut sur la plateforme concernée avant de publier un correctif.

## Sauvegarde à conserver en dehors de GitHub

Garder deux copies indépendantes (disque débranché et stockage chiffré) du code
Git complet, des dernières archives Windows, Android et Linux, de leurs SHA-256
et des données de chaque appareil. GitHub ne garantit pas la conservation éternelle
des Releases ; les anciens dépôts, runners et dépendances peuvent disparaître.

**Important : une sauvegarde ZIP créée par ce script n'est PAS chiffrée.**
Ne pas la publier, l'envoyer sur GitHub ou la partager si elle contient des
paramètres personnels, des cookies ou des médias privés.

Fermer l’application avant la copie. Utiliser un clone Git complet avec Python
3.12. Pour un clone superficiel, exécuter d’abord `git fetch --unshallow --tags`.
Créer la sauvegarde en dehors du dépôt et des dossiers à copier.

    git fetch --all --tags
    python scripts/offline_backup.py create --repository . --output ../all-download-source.zip
    python scripts/offline_backup.py verify ../all-download-source.zip

Garder le fichier .sha256 à côté du ZIP sans renommer les fichiers. Les espaces
et accents sont acceptés. Le Git bundle
contient les références Git locales réellement récupérées, pas les branches
distantes qui n'ont jamais été fetch. Il faudra toujours sauvegarder séparément
les archives binaires publiées si les outils de compilation deviennent introuvables.

En option, depuis une installation portable Windows/Linux, inclure les sept
dossiers médias et Donnees/config.json (ainsi que les éventuels cookies) :

    python scripts/offline_backup.py create --repository . --output ../all-download-prive.zip --data-root "D:/All-Download" --accept-unencrypted

Les dossiers de téléchargement personnalisés situés ailleurs doivent être
copiés séparément. Le script exclut les profils WebView2, les caches, les
espaces temporaires et les extensions de clés
cryptographiques courantes. Les clés de signature Android (.p12), alias,
mots de passe GitHub Actions et secrets doivent être sauvegardés **séparément
dans un coffre chiffré**, avec une procédure documentée pour leur restauration.

Restauration dans un dossier qui **n'existe pas encore**, sans réseau ni
remplacement destructeur de fichiers :

    python scripts/offline_backup.py verify ../all-download-prive.zip
    python scripts/offline_backup.py restore ../all-download-prive.zip --destination ../All-Download-Restaure

Le script prépare la copie dans un dossier temporaire puis la rend disponible
une fois la restauration terminée. Il conserve les références Git du bundle
sans connecter le dépôt restauré à un serveur. Il restaure aussi les données
exportées et les droits d’exécution des outils Linux de `Donnees/bin/`.

Le [test de restauration](https://github.com/anderson76389/All-Download/actions/workflows/test-offline-recovery.yml)
compare les références du dépôt et de sa copie puis contrôle les objets Git.
Faire également un essai sur une autre machine avec ses propres données.
La restauration n’installe pas le logiciel.

## Contrôle des versions publiées

L’[audit des téléchargements](https://github.com/anderson76389/All-Download/actions/workflows/audit-three-platform-releases.yml)
vérifie les empreintes des fichiers publiés pour les trois plateformes. Pour
Linux, il compare aussi le contenu de chaque fichier, les permissions et les
liens des archives `.tar.gz` et `.tar.xz`. Il contrôle la présence de l’application,
de yt-dlp, de FFmpeg, de ffprobe et de Deno avec le droit d’exécution.

## Vérifications avant mise à jour (3 versions)

1. Sauvegarder une installation et ses paramètres, de préférence avec plusieurs
   téléchargements de test terminés et interrompus.
2. Vérifier les fichiers .sha256 et l'origine GitHub ; sur Android vérifier la
   signature identique et le versionCode croissant.
3. Tester la transition depuis la version N-1, puis interruption du réseau,
   manque d'espace, annulation, reprise et ouverture après redémarrage.
4. Android : le système demande toujours une confirmation ; vérifier la file,
   les préférences et Téléchargements/All-Download après mise à jour.
5. Windows : vérifier les éditions Portable et Classique, conserver le dossier
   précédent jusqu'à confirmation que toutes les données sont accessibles.
6. Linux : extraire la nouvelle version à côté de l'ancienne, contrôler SHA-256,
   sauvegarder Donnees/ puis ne remplacer que les fichiers applicatifs. Les
   mises à jour Linux restent manuelles.
7. Vérifier RAM/CPU/stockage et disparition des processus après fermeture avec
   les scripts de diagnostic existants. Comparer repos, activité et fermeture.

## Maintenir sans casser

- Les contrôles de dépendances sont manuels avant chaque Release et les PR doivent être validées,
  **jamais une fusion automatique** des nouvelles bibliothèques.
- Après changement de yt-dlp/FFmpeg, exécuter les tests des sites, des formats
  Twitch 1080p/720p natifs et de conversion, avec rollback prévu.
- N'exécuter les suites coûteuses d'émulateurs Android que sur modification
  pertinente, pas en boucle sans besoin.
- Conserver tes quatre premières et quatre dernières Releases comme demandé,
  et archiver les versions de secours hors de GitHub avant une suppression.
- Les empreintes SHA-256 détectent les altérations ; elles ne remplacent pas
  une signature d'éditeur ni ne protègent d'une compromission de GitHub.
- Les protections contre les changements de YouTube/Twitch nécessitent de la
  maintenance future ; aucune application n'a de compatibilité garantie à vie.

## Vérifications complémentaires après la sortie stable 1.0

Les Releases stables Windows Build 192, Android 1.0.0 et Linux 1.0.0 x86_64
ont été publiées le 13 novembre 2026. Leur publication et les tests CI
ne remplacent **pas** les essais sur appareils physiques ni une restauration
hors ligne. **Stable ne veut pas dire vérifiée sur chaque appareil ni sur
chaque site distant.** La validation N-1 → N sur un HONOR Magic V6,
les tests d'endurance RAM/CPU/batterie et une restauration complète sur machine
physique doivent être documentés séparément dans l'issue #60 ; ils ne sont pas
attestés par les émulateurs.

Avant toute mise à jour risquée, conserver une version de secours, les données
portables et la clé Android dans un coffre chiffré. Les sites tiers évoluent :
leur compatibilité ne peut pas être garantie à vie.

## Vérifier une archive téléchargée sans réseau

Conserver l'archive de Release et son fichier .sha256 au même endroit.

    python scripts/verify_release_asset.py All-Download-Portable-Windows.zip
    python scripts/verify_release_asset.py All-Download-Android-1.0.0.apk
    python scripts/verify_release_asset.py All-Download-Linux-x86_64.tar.xz

Le contrôle refuse les fichiers altérés, les checksums associés à un autre nom et
les lignes de checksum anormalement volumineuses. Une empreinte fournie par le
même serveur compromis que le binaire ne garantit pas à elle seule l'identité
de l'éditeur : vérifier aussi les signatures Android et la provenance des builds.

## Surveillance légère des dépendances

Un seul workflow GitHub Actions hebdomadaire lit les métadonnées des trois
projets amont officiels : yt-dlp, FFmpeg-Builds, TwitchDownloader.
Aucun téléchargement de média, aucune compilation, aucune PR automatique et
aucune mise à jour silencieuse. Les versions sont affichées dans le résumé
GitHub Actions et doivent être examinées humainement. La surveillance est
conditionnée à la disponibilité de GitHub Actions.


## Sécuriser la branche principale et le cycle des Releases

Au 13 novembre 2026, la branche `main` n'est pas protégée : cette configuration
**doit être effectuée dans les paramètres GitHub du dépôt**. La présence d'une CI
ou d'un fichier CODEOWNERS n'impose pas de protection à elle seule.

1. Dans GitHub, ouvrir **Settings → Rules → Rulesets** (ou **Settings → Branches**),
   créer une règle active pour la branche `main`.
2. Exiger une pull request avant modification de `main` ; refuser la suppression
   et les pushes forcés. Pour un dépôt géré seul, ne pas imposer une approbation
   par un autre utilisateur si cela empêche toutes les fusions.
3. Exiger le statut **Python safety checks (no media/network)** du workflow
   `Fast pre-merge safety (no release)` (toujours lancé sur chaque PR vers
   `main`). Ne pas imposer les builds Windows/Android/Linux comme statuts
   obligatoires sur chaque PR : leurs déclenchements sont conditionnés aux
   fichiers modifiés et pourraient bloquer les corrections de documentation.
4. Si un changement touche réellement une plateforme, vérifier également ses
   compilations et ses tests fonctionnels dans la PR, puis fusionner seulement
   quand les résultats nécessaires sont verts. Ne pas contourner les échecs.
5. L'audit publié `Ultimate three-platform release audit` est déclenché après
   les workflows de compilation/publication réussis pour la plateforme concernée.
   Il doit valider les archives **réellement publiées**, dont leurs SHA-256.
   Un rapport d'audit échoué impose enquête ; les logiciels déjà publiés ne sont
   pas automatiquement retirés.

Conserver hors de GitHub l'archive Git complète, les fichiers de Release
officiels et leurs SHA-256, les paramètres locaux, ainsi que la clé Android
`.p12` et son mot de passe dans un coffre **chiffré et distinct**. Sur Android,
l'installation de la version suivante doit utiliser le même certificat et un
`versionCode` supérieur ; les essais réels sur HONOR Magic V6 restent à
renseigner dans l'issue #60.

**Limites à ne pas masquer :** la compilation Linux 1.0.0 couvre x86_64 et non
toutes les architectures Linux ; aucun installateur `.deb`/`.rpm` n'est
certifié. La présence d'une empreinte SHA-256 ne prouve pas, seule, l'identité
d'un éditeur Windows ; la signature de code Windows nécessiterait un certificat
approprié. Aucun rapport automatisé ne peut certifier zéro fuite de mémoire
ou de batterie sur tous les matériels.

## Revue des protections de publication du 19 décembre 2026

Les trois chaînes de publication utilisent des révisions précises des actions
GitHub. Pour mettre à jour une action, vérifier la révision dans le dépôt
d’origine, remplacer son identifiant complet et faire valider la modification
par les tests de la PR. Le commentaire de version sert de repère.

| Étape | Contrôle appliqué |
|---|---|
| Compilation | Lecture seule sur le dépôt. Git ne conserve pas les identifiants du checkout. |
| Windows | Un second environnement vérifie les empreintes des ZIP, les exécutables x64 et l’installateur avant de publier depuis main. |
| Android | Le travail de signature reçoit uniquement l’APK à signer et les outils du SDK. Il n’exécute ni checkout ni Gradle. Seule l’étape de signature reçoit les quatre secrets. |
| Linux | Le téléchargement de yt-dlp et FFmpeg exige les empreintes SHA-256 des fichiers GitHub avant utilisation. Le résumé indique les versions et empreintes. |
| Publication | Seul le travail de publication de chaque chaîne peut écrire dans le dépôt. Il contrôle les fichiers avant la création de la Release. L’audit indépendant les revérifie après publication. |

Les fichiers intermédiaires de transfert Windows et Android sont conservés
un jour dans Actions. L’APK intermédiaire non signé sert uniquement à la
signature. Installer les fichiers provenant des [Releases officielles](https://github.com/anderson76389/All-Download/releases).
Les changements limités au fichier de publication Android ou Linux ne lancent
plus de publication lors de la fusion. Le déclenchement manuel reste disponible.

### Limites et suivi

- Les ZIP Windows et les archives Linux disposent d’empreintes. Une signature
  d’éditeur indépendante pour ces deux éditions reste à mettre en place avec
  l’identité de l’éditeur. Les empreintes téléchargées depuis la même source
  ne prouvent pas à elles seules cette identité.
- Android contrôle le certificat de publication, le nom du paquet, la version
  et la signature v2. Le manifeste désactive la sauvegarde automatique et le
  trafic en clair pour les composants Android qui respectent ce réglage.
  Le service de téléchargement et le fournisseur de fichiers ne sont pas exportés.
- Au moment de la revue, GitHub indiquait que la branche main était sans
  protection. Le suivi [#60](https://github.com/anderson76389/All-Download/issues/60)
  décrit les règles de branche souhaitées, les essais physiques et la copie
  hors ligne à conserver. Les tests de publication ne certifient ni les appareils
  réels ni les services Internet tiers.
