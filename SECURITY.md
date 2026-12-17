# Security policy

## Supported versions

Security fixes are made to the latest release of Quant4D only. Upgrade before reporting, in case the problem is already fixed.

## Reporting a vulnerability

Please do not open a public issue, discussion or pull request for a security problem.

Report it privately, either:

- through GitHub: [Report a vulnerability](https://github.com/bryandesser/Quant4D/security/advisories/new), or
- by email to bryan.d.esser@gmail.com with `Quant4D security` in the subject.

Please include:

- the Quant4D version, operating system and how you installed it
- what the problem allows an attacker to do
- steps to reproduce it, with a small example file if one is needed

## What to expect

Quant4D is maintained by a small research group, so these are targets rather than guarantees:

- an acknowledgement within 14 days
- an assessment, and a plan if the report is confirmed, within 30 days

A fix is released before the details are made public. You will be credited unless you prefer not to be.

## Scope

Quant4D is a desktop application that opens local data files. Examples of problems in scope:

- a crafted data, mask or settings file that runs code or writes outside the chosen folder
- unsafe handling of file paths during import or export
- a compromised release package or CI workflow

Problems in third-party dependencies should be reported to those projects. Tell us too if Quant4D makes one exploitable.
