from django.dispatch import Signal

# Inviato dopo ogni scrittura di una voce di catalogo: ``catalog_changed.send(sender=None, catalog="<chiave>")``.
catalog_changed = Signal()
