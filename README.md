# GoodHome Home Assistant Integration

[![hacs_badge](https://img.shields.io/badge/HACS-Custom-41BDF5.svg)](https://github.com/hacs/integration)
![Version](https://img.shields.io/badge/version-2.0.0-blue.svg)
![Home Assistant](https://img.shields.io/badge/Home%20Assistant-2024.11+-brightgreen.svg)

Intégration Home Assistant complète pour les radiateurs connectés **GoodHome** (marque Kingfisher - Castorama/Brico Dépôt).

## 📋 Fonctionnalités

### Plateformes supportées
- ✅ **Climate** - Contrôle complet du thermostat avec attribut `eco_reason`
- ✅ **Sensor** - Température, humidité, puissance, consommation, jours d'apprentissage
- ✅ **Binary Sensor** - Connectivité, problèmes, auto-apprentissage
- ✅ **Switch** - Détection fenêtre ouverte, présence, auto-apprentissage, mode manuel
- ✅ **Select** - Sélection des modes targetMode (13 modes disponibles)
- ✅ **Number** - Réglage des températures confort, éco et hors-gel

### Caractéristiques principales
- 🔐 Authentification par email/password avec refresh token automatique
- 🚀 Cache HTTP 304 Not Modified pour optimiser les performances
- 🔄 État optimiste avec polling de confirmation (40s max)
- 🌐 Support complet de l'API GoodHome officielle
- 🎯 100% compatible avec le projet ESPHome_GoodHome
- 🇫🇷🇬🇧 Interface multilingue (français et anglais)
- ⚙️ Configuration via interface utilisateur (config flow)
- 📊 Calcul automatique de la consommation électrique
- 🎓 Suivi de la période d'apprentissage (14 jours)
- 🏠 Détection automatique d'absence avec mode éco

## 📦 Installation

### Pré-requis

⚠️ **Important** : Avant d'installer cette intégration, votre radiateur GoodHome doit être connecté au cloud GoodHome. Cette opération se fait depuis l'application mobile officielle **GoodHome** (disponible sur Android et iOS).

### Via HACS (recommandé)

[![Open your Home Assistant instance and open a repository inside the Home Assistant Community Store.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=K0n3k&repository=Goodhome_HomeAssistant&category=integration)

### Installation manuelle

1. Copiez le dossier `custom_components/goodhome` dans votre dossier `custom_components` de Home Assistant
2. Redémarrez Home Assistant

## ⚙️ Configuration

### Via l'interface utilisateur (recommandé)

1. Allez dans **Paramètres** → **Appareils et services**
2. Cliquez sur **Ajouter une intégration**
3. Recherchez **GoodHome**
4. Entrez vos identifiants GoodHome (email et mot de passe)
5. Vos thermostats apparaîtront automatiquement !

### Ancienne configuration YAML

La configuration par `configuration.yaml` n'est plus utilisée. Si vous aviez :

```yaml
goodhome:
  email: !secret goodhome_email
  password: !secret goodhome_password
```

le compte est importé automatiquement au démarrage dans **Paramètres** → **Appareils et services**, avec ses options, la reconnexion après changement de mot de passe et la détection des nouveaux radiateurs. Une notification dans **Paramètres** → **Réparations** vous invite ensuite à retirer la section `goodhome:` puis à redémarrer.

Une configuration avec `user_id` et `token` ne peut pas être importée (pas de mot de passe) : ajoutez l'intégration depuis l'interface.

### Options

Dans **Paramètres** → **Appareils et services** → **GoodHome** → **Configurer** :

- **Intervalle d'actualisation** : fréquence d'interrogation du cloud GoodHome, de 30 s à 1 h (60 s par défaut).
- **Puissance des radiateurs** : puissance nominale d'un radiateur, utilisée par le capteur de consommation. Utile quand le nom du modèle n'indique pas la puissance. Mettez 0 pour revenir à la valeur du modèle.

L'intégration se recharge automatiquement après un changement d'option.

## 📱 Entités créées

Pour chaque thermostat GoodHome, les entités suivantes sont créées. Elles sont regroupées sur la page de l'appareil, qui affiche aussi le modèle (ex. `DLRIRFH1800`) et les versions firmware / matériel.

Un radiateur ajouté dans l'application GoodHome apparaît tout seul à l'actualisation suivante, sans recharger l'intégration.

### Climate
- `climate.xxx` - Contrôle du thermostat
  - Température cible
  - Modes HVAC :
    - **Auto** : le radiateur suit son planning (mode manuel désactivé)
    - **Heat** : manuel, température confort
    - **Off** : hors-gel
  - Action affichée : **Chauffe** quand le radiateur consomme (taux de chauffe > 0), sinon **Inactif**
  - Presets (Confort, Éco, Manuel, Absence)
  - Attributs étendus :
    - `eco_reason` : `manual` / `absence` / `schedule` / `null`
    - `self_learning_days` : Progression de l'apprentissage (0-14)
    - `temperature_range` : `cold` / `medium` / `hot`
    - `temperature_color` : Code couleur pour l'interface

### Sensors
- `sensor.xxx_temperature` - Température actuelle
- `sensor.xxx_target_temperature` - Température cible
- `sensor.xxx_humidity` - Humidité
- `sensor.xxx_duty_cycle` - Cycle de chauffe (%)
- `sensor.xxx_power_consumption` - Consommation électrique calculée (W)
- `sensor.xxx_comfort_temp` - Température confort ¹
- `sensor.xxx_eco_temp` - Température éco ¹
- `sensor.xxx_antifreeze_temp` - Température hors-gel ¹
- `sensor.xxx_self_learning_days` - Jours d'apprentissage (0-14, diagnostic)
- `sensor.xxx_device_info` - Informations appareil (diagnostic)

¹ Doublons en lecture seule des entités `number` : désactivés par défaut sur les nouvelles installations (activables dans les paramètres de l'entité).

### Binary Sensors (diagnostic)
- `binary_sensor.xxx_connectivity` - État de connexion
- `binary_sensor.xxx_self_learning_improve` - Amélioration auto-apprentissage
- `binary_sensor.xxx_problem` - Détection de problème

### Switches (configuration)
- `switch.xxx_open_window_detection` - Détection fenêtre ouverte
- `switch.xxx_presence_sensor` - Détecteur de présence
- `switch.xxx_self_learning` - Mode auto-apprentissage
- `switch.xxx_manual_mode` - Mode manuel (noprog)

### Select
- `select.xxx_target_mode` - Sélection du mode de fonctionnement (13 modes, voir ci-dessous)

### Number (configuration)
- `number.xxx_comfort_temperature` - Température confort (7-30°C, pas de 0.5°C)
- `number.xxx_eco_temperature` - Température éco (7-30°C, pas de 0.5°C)
- `number.xxx_antifreeze_temperature` - Température hors-gel (7-30°C, pas de 0.5°C)

Les attributs supplémentaires des entités restent disponibles dans les templates mais ne sont plus enregistrés dans l'historique (ils l'étaient à chaque actualisation, souvent en double), sauf `eco_reason`, `target_mode_value` et `fault_code`.

## 🎯 Modes targetMode

L'entité `select.xxx_target_mode` permet de contrôler finement le comportement du radiateur avec les 13 modes disponibles.

L'interface affiche le nom du mode dans la langue de Home Assistant. Dans les automations et scripts, utilisez la colonne **Option** (identique quelle que soit la langue) :

```yaml
action: select.select_option
target:
  entity_id: select.salon_target_mode
data:
  option: forced_comfort
```

| Mode | Option | Valeur | Description |
|------|--------|--------|-------------|
| Par défaut | `default` | 0 | Mode provisoire, retour au défaut |
| Manuel Confort | `manual_comfort` | 1 | Manuel à température confort |
| Manuel Éco | `manual_eco` | 2 | Manuel à température éco |
| Manuel Hors-gel | `manual_frost` | 3 | Manuel anti-gel (OFF) |
| Absence longue | `long_absence` | 5 | Absence longue durée (holidayTimeout) |
| Override | `override` | 8 | Manuel avec température override |
| Forcé Confort | `forced_comfort` | 9 | Forcé confort avec retour auto |
| Forcé Éco | `forced_eco` | 10 | Forcé éco avec retour auto |
| Absence courte | `short_absence` | 12 | Absence courte (overrideTime) |
| **Éco auto (absence)** | `eco_auto_absence` | **30** | **Éco automatique après 20+ min sans présence** |
| Auto Confort | `auto_comfort` | 60 | Mode auto période présence |
| Auto Éco | `auto_eco` | 61 | Mode auto période absence |
| Manuel | `manual` | 70 | Mode manuel (mise à jour récente) |

⚠️ Jusqu'à la version 1.0.0, les options étaient les libellés français (`Forcé Confort`…). Les automations qui les utilisent doivent passer aux identifiants ci-dessus.

### 🆕 Mode 30 - Détection d'absence automatique

Le **mode 30** est un mode spécial qui se déclenche automatiquement :
- 📡 Le radiateur détecte l'absence de présence pendant plus de 20 minutes
- 🌡️ Il passe automatiquement en température éco pour économiser l'énergie
- ↩️ Retour automatique au mode normal dès détection de présence
- 📊 Visible dans l'attribut `eco_reason` du climate : `"absence"`

**Note** : Ce mode n'est pas sélectionnable manuellement, il est géré par le radiateur lui-même.

## 🔌 Compatibilité API

Cette intégration utilise les mêmes endpoints et headers que l'application GoodHome officielle :

- **Socket.io** : `authorization: Bearer {token}`
- **API v1** : `access-token: {token}` + `if-none-match: {etag}`
- **Cache HTTP 304** : Optimisation de la bande passante
- **Paramètres booléens** : Format `true/false` JSON

Référence : Compatible avec [ESPHome_GoodHome](https://github.com/Benichou34/ESPHome_GoodHome)

## 📊 Performances

Grâce au cache HTTP 304 Not Modified :
- **Sans cache** : ~1-2 secondes par requête
- **Avec cache 304** : ~0.3-0.6 secondes par requête
- **Gain** : 50-70% de réduction du temps de réponse

## 🔧 Suivi d'énergie

La consommation électrique est maintenant **calculée automatiquement** par le sensor `sensor.xxx_power_consumption` !

Le calcul utilise :
- Le **duty_cycle** (pourcentage de chauffe actif)
- La **puissance nominale** extraite du modèle (ex: DLRIRFH1800 = 1800W), ou celle saisie dans les [options](#options) si le modèle ne l'indique pas

Formule : `Consommation (W) = (duty_cycle / 100) × puissance_nominale`

### Intégration dans le tableau de bord énergie

Pour suivre l'énergie consommée, créez un sensor d'intégration dans `configuration.yaml` :

```yaml
sensor:
  - platform: integration
    source: sensor.xxx_power_consumption
    name: "Chauffage XXX Energy"
    unit_prefix: k
    round: 2
    method: left
```

Ce sensor peut ensuite être ajouté au **tableau de bord énergie** de Home Assistant.

## 🐛 Dépannage

### Les entités n'apparaissent pas
1. Vérifiez que l'intégration est bien activée dans **Paramètres** → **Appareils et services**
2. Consultez les logs : **Paramètres** → **Système** → **Journaux**
3. Redémarrez Home Assistant

### Un radiateur retiré de l'application reste affiché
Ses entités passent indisponibles. Pour le supprimer de Home Assistant : page de l'appareil → menu **⋮** → **Supprimer**. Ce n'est possible que pour un radiateur qui n'est plus sur le compte GoodHome.

### Erreur 401 (Unauthorized)
- Vérifiez vos identifiants GoodHome
- Le token est automatiquement rafraîchi, attendez 1 minute

### Mot de passe GoodHome modifié
Inutile de supprimer l'intégration : Home Assistant affiche une notification **Nouvelle authentification requise**. Cliquez sur **Reconfigurer** dans **Paramètres** → **Appareils et services**, entrez le nouveau mot de passe, et l'intégration se reconnecte en conservant vos entités et leurs réglages.

### Les modifications ne sont pas prises en compte
- L'intégration utilise un système optimiste avec polling de confirmation (40 secondes max)
- Vérifiez la connectivité de vos radiateurs

### Signaler un problème
Joignez le fichier de diagnostics à votre ticket : **Paramètres** → **Appareils et services** → **GoodHome** → menu **⋮** → **Télécharger les diagnostics**. Email, mot de passe, jetons et identifiants réseau en sont retirés automatiquement ; relisez-le quand même avant de le partager.

## 📝 Logs

Pour activer les logs de debug (temporairement) :

```yaml
logger:
  default: info
  logs:
    custom_components.goodhome: debug
```

## 🤝 Contribution

Les contributions sont les bienvenues ! N'hésitez pas à :
- Ouvrir une issue pour signaler un bug
- Proposer une pull request pour une amélioration
- Partager vos retours d'expérience

### Tests

Les tests utilisent [pytest-homeassistant-custom-component](https://github.com/MatthewFlamm/pytest-homeassistant-custom-component) et tournent sous Linux (comme Home Assistant) :

```bash
pip install -r requirements_test.txt
pytest
```

À chaque push et pull request, GitHub Actions lance les tests, `hassfest` (validation officielle de Home Assistant) et la validation HACS.

## 📄 Licence

Ce projet est sous licence MIT.

## 👏 Remerciements

- [ESPHome_GoodHome](https://github.com/Benichou34/ESPHome_GoodHome) pour la documentation de l'API
- La communauté Home Assistant

## 🔗 Liens utiles

- [Documentation Home Assistant](https://www.home-assistant.io/)
- [Forum Home Assistant](https://community.home-assistant.io/)
- [GoodHome (Kingfisher)](https://www.kingfisher.com/en/about-us/goodhome.html)

---

**Développé avec ❤️ pour la communauté Home Assistant**
