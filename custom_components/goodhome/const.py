"""Constants for GoodHome integration."""

DOMAIN = "goodhome"

# Constantes pour le polling de confirmation
POLLING_MAX_ATTEMPTS = 8  # Nombre maximum de tentatives (8 × 5s = 40s)
POLLING_INTERVAL = 5  # Intervalle entre chaque tentative (secondes)
DEBOUNCE_DELAY = 3  # Délai avant d'envoyer la commande de température (secondes)

# Options (bouton « Configurer » de l'intégration)
CONF_SCAN_INTERVAL = "scan_interval"
DEFAULT_SCAN_INTERVAL = 60  # secondes
MIN_SCAN_INTERVAL = 30
MAX_SCAN_INTERVAL = 3600
CONF_POWER_OVERRIDES = "power_overrides"  # {device_id: puissance en W}
MAX_POWER = 10000  # W
