"""Free-form operation: runs any PowerShell text with the app's Exchange role.

This is deliberately not allow-listed. Anyone who can run this operation can run any cmdlet the
app's Exchange role group allows, including destructive ones. Assign the app a least-privilege role
group (see README.md) and do not build the command text from untrusted alert fields.
"""
from connectors.core.connector import get_logger
from .constants import LOGGER_NAME
from .operations import supported_operations

logger = get_logger(LOGGER_NAME)


def execute_powershell_command(config, params):
    logger.info('execute_powershell_command: free-form command requested')
    return supported_operations['execute_powershell_command'](config, params)
