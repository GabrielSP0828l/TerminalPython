"""Registra uma falha repetida uma vez; as repetições vão para DEBUG até ela mudar."""

import logging


class RepeatedLog:
    def __init__(self, logger):
        self.logger = logger
        self._key = None

    def log(self, key, level, message, *args):
        if key == self._key:
            self.logger.debug(message, *args)
            return
        self._key = key
        self.logger.log(level, message, *args)

    def reset(self):
        """Chamado no sucesso: a próxima falha volta a aparecer no nível normal."""
        self._key = None


def repeated_log(owner, logger, attribute="_repeated_log"):
    """Instância por objeto, criada sob demanda (não exige mexer no construtor)."""
    instance = getattr(owner, attribute, None)
    if instance is None:
        instance = RepeatedLog(logger)
        setattr(owner, attribute, instance)
    return instance
