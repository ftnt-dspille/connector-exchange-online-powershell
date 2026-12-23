# Run Exchange Online PowerShell with certificate auth

A custom Exchange Online PowerShell connector: signs in with a certificate and runs 28 typed Exchange Online operations, plus one free-form PowerShell operation.

Setup, permissions and operations: [exchange-online-powershell/README.md](exchange-online-powershell/README.md).

## Install

Download it from soarshelf: https://soarshelf.pages.dev/items/run-exchange-online-powershell-with-certificate-auth

License: MIT.

## Tests

The tests need no tenant. They run the connector against recorded Exchange answers.

```sh
pip install pytest -r exchange-online-powershell/requirements.txt
python -m pytest
```
