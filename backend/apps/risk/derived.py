from apps.entities import hooks


@hooks.before_save("risk_scenario")
def _scenario_before_save(obj, user, event):
    """Un salvataggio manuale dello scenario convalida i fattori di applicabilità proposti dal seed."""
    if event == "update" and user is not None:
        obj.factors_to_verify = False
