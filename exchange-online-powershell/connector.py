from connectors.core.connector import Connector
from connectors.core.connector import get_logger, ConnectorError
from .operations import supported_operations, health_check
from .runner import read_settings
from .constants import LOGGER_NAME

logger = get_logger(LOGGER_NAME)


class Exchange_online_powershell(Connector):

    def execute(self, config, operation, params, *args, **kwargs):
        logger.info('In execute() | Operation: {}'.format(operation))
        operation_func = supported_operations.get(operation)
        if not operation_func:
            raise ConnectorError('Unsupported operation: {}'.format(operation))
        # Vendor errors are raised verbatim from runner.run_script; validation errors name the field.
        return operation_func(config, params)

    def check_health(self, config, *args, **kwargs):
        """Checks the configuration, then signs in and runs one read (Get-AcceptedDomain)."""
        logger.info('In check_health()')
        read_settings(config)
        if not health_check(config):
            raise ConnectorError('Health check failed: Get-AcceptedDomain returned no accepted domain')
        return True
