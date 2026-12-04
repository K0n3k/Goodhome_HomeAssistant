# Changelog

Toutes les modifications notables de ce projet seront documentées dans ce fichier.

Le format est basé sur [Keep a Changelog](https://keepachangelog.com/fr/1.0.0/),
et ce projet adhère au [Semantic Versioning](https://semver.org/lang/fr/).

## [2.0.0] - 2026-12-04

### ⚠️ Changement incompatible
- Les options de `select.xxx_target_mode` sont désormais des identifiants stables (`forced_comfort`, `auto_eco`…) au lieu des libellés français. L'interface les affiche traduits (français ou anglais), mais les automations qui utilisent `Forcé Confort` & co doivent être mises à jour (voir le tableau du README)
- La configuration YAML (`goodhome:` dans configuration.yaml) n'est plus utilisée : un compte email / mot de passe est importé automatiquement dans l'interface, et une notification de réparation demande de retirer la section. Une configuration par jeton (`user_id` / `token`) doit être refaite depuis l'interface
- Home Assistant 2024.11 minimum (au lieu de 2024.1)

### Ajouté
- ⚙️ Options : intervalle d'actualisation (30 s à 1 h) et puissance nominale par radiateur pour le capteur de consommation
- 🌐 Les modes du select sont traduits selon la langue de Home Assistant
- 🩺 Téléchargement des diagnostics, sans email, mot de passe ni jetons
- 🏷️ La page de chaque radiateur affiche son modèle et ses versions firmware et matériel (mises à jour quand le firmware change)
- 🗓️ Mode **Auto** sur le thermostat : le radiateur reprend son planning (comme dans ESPHome_GoodHome, Heat et Off activent le mode manuel)
- 🔥 Le thermostat affiche **Chauffe** / **Inactif** selon le taux de chauffe
- 🗂️ Page de l'appareil rangée : switches et consignes dans « Configuration », capteurs de connexion, de défaut et d'apprentissage dans « Diagnostic » ; les capteurs de consigne (doublons des `number`) sont désactivés par défaut sur les nouvelles installations
- 💾 Base de données allégée : les attributs supplémentaires ne sont plus enregistrés dans l'historique (toujours disponibles dans les templates)
- 🌐 Le preset « Manuel » du thermostat est traduit
- ➕ Un radiateur ajouté dans l'application GoodHome apparaît sans recharger l'intégration ; un radiateur retiré du compte peut être supprimé depuis sa page
- 🔐 Reconnexion après un changement de mot de passe GoodHome : Home Assistant demande le nouveau mot de passe au lieu d'obliger à supprimer et réajouter l'intégration (entités et réglages conservés)

### Sécurité
- 🔒 Les requêtes vers GoodHome ne suivent plus les redirections HTTP : le jeton et les identifiants ne peuvent plus être renvoyés vers un autre serveur
- 🔒 Le service `goodhome.identify_device` n'envoie au cloud que l'identifiant d'un radiateur connu (avant, une valeur arbitraire finissait dans l'URL de la requête)
- 🔒 Les diagnostics masquent l'identifiant du compte dans le message de la dernière erreur
- 🔒 Le jeton d'accès ne peut plus apparaître dans les journaux ni dans les diagnostics : certaines erreurs réseau recopiaient les en-têtes de la requête dans leur message

### Corrigé
- 🐛 Le réglage de température du thermostat (climate) plantait : `set_temperature` était défini deux fois dans le client API
- 🐛 Expiration du token : un refus au handshake Socket.io n'était jamais rattrapé, l'intégration restait bloquée jusqu'au redémarrage
- 🐛 Une erreur API renvoyait une liste vide : au démarrage, aucune entité n'était créée ; HA réessaie désormais (`ConfigEntryNotReady`)
- 🐛 Identifiants refusés au démarrage : erreur explicite au lieu d'une intégration à moitié chargée
- 🐛 Les commandes (switch, select, number, climate) bloquaient l'appel de service jusqu'à 40 s ; la confirmation se fait maintenant en arrière-plan
- 🐛 Un échec de commande lève une erreur visible dans l'interface au lieu d'être seulement journalisé
- 🐛 Quand le cloud GoodHome est injoignable, les entités passent indisponibles au lieu d'afficher des valeurs périmées
- 🐛 Le flux d'options ne s'ouvrait plus depuis HA 2025.12
- 🐛 Le service `goodhome.identify_device` n'existait qu'avec la configuration YAML ; il est disponible avec la configuration par l'interface et signale les erreurs
- 🐛 Le capteur « apprentissage en amélioration » n'avait pas de nom propre (il s'appelait comme le radiateur) ; noms traduits pour les capteurs binaires
- 🐛 Consommation électrique « inconnue » au lieu de 0 W quand la puissance du radiateur n'est pas connue (renseignez-la dans les options)
- 🐛 Le même compte pouvait être ajouté deux fois avec une casse d'email différente (`Me@x.com` / `me@x.com`)
- 🐛 Le sélecteur de mode restait disponible quand son radiateur était hors ligne
- 🐛 Le mode 0 (« par défaut ») n'est plus affiché comme Off : le thermostat montre Auto ou Heat selon le mode manuel
- 🐛 Le capteur « Problème » ne s'allume plus quand le cloud renvoie un code de défaut vide
- 🐛 La valeur optimiste d'un `number` non confirmé restait affichée indéfiniment
- 🐛 Plantage des attributs du climate quand `targetTemp` est vide
- 🐛 Le mode 30 (éco auto après absence) est affiché comme preset `eco` au lieu de `manual`
- 🐛 Plateforme select en configuration YAML (KeyError)
- 🐛 `climate.set_temperature` avec un `hvac_mode` ignorait le mode ; il est maintenant appliqué (avec Off, seul le hors-gel est envoyé)
- 🐛 `climate.turn_on` / `climate.turn_off` étaient refusés : Off passe en hors-gel, On rend la main au planning (Auto)
- 🐛 Une consigne hors pas (19,25 °C) était envoyée arrondie à 19,2 °C et jamais confirmée ; elle est ramenée au demi-degré
- 🐛 Une réponse de connexion sans jeton demandait un nouveau mot de passe ; c'est désormais traité comme une panne passagère du cloud
- 🐛 Une réponse illisible (encodage invalide) n'était pas rattrapée
- 🐛 Après une commande, l'actualisation suivante relit toute la liste des radiateurs au lieu de s'appuyer sur le cache
- 🔧 La confirmation des commandes vérifie toutes les 10 s (4 fois) au lieu de 5 s (8 fois) : HA n'actualise pas plus souvent que toutes les 10 s sur demande
- 🔧 `hacs.json` : suppression de la clé obsolète `domains`, ajout de la version minimale de HA

### Technique
- Client API asynchrone (aiohttp, session partagée sans cookies, comme le client d'origine) au lieu de `requests` dans un thread : plus de thread bloqué par appel
- Le coordinateur reçoit son entrée explicitement, comme l'exige HA 2026.8
- Données d'exécution dans `entry.runtime_data` au lieu de `hass.data`
- Une seule classe de base pour toutes les entités et un seul chemin d'installation

## [1.0.0] - 2025-11-11

### Ajouté
- 🎉 Version initiale de l'intégration GoodHome
- ✅ Support complet de la plateforme Climate (thermostat)
- ✅ Support des Sensors (température, humidité, duty cycle, etc.)
- ✅ Support des Binary Sensors (connectivité, problèmes, auto-apprentissage)
- ✅ Support des Switches (fenêtre, présence, auto-apprentissage, mode manuel)
- ✅ Support des Select pour les modes targetMode (12 modes)
- 🔐 Authentification email/password avec refresh token automatique
- 🚀 Optimisation HTTP 304 Not Modified pour le cache
- 🔄 État optimiste avec polling de confirmation (40 secondes max)
- 🌐 Headers conformes à l'application GoodHome officielle
- 🇫🇷 Traductions françaises et anglaises
- ⚙️ Configuration via interface utilisateur (config flow)
- 📱 Regroupement des entités par appareil
- 🎯 Compatible avec les modes ESPHome_GoodHome

### Optimisations
- Cache ETag pour réduire la bande passante (50-70% de gain)
- Polling intelligent avec constantes centralisées (8 × 5s = 40s)
- Invalidation automatique du cache après modification

### Technique
- API Socket.io pour la connexion initiale
- API REST v1 pour les commandes et états
- Headers `access-token` et `if-none-match` conformes
- Paramètres booléens au format JSON (`true/false`)
- Support des modes targetMode 0-70
