# CV Templates

This directory contains your personal CV template files.
It is gitignored — .docx files here are never committed to the repo.

## Required files

| Filename           | Description                              |
|--------------------|------------------------------------------|
| devops.docx        | DevOps / Platform / SRE focused CV       |
| nvidia.docx        | DevOps CV with CI/CD emphasis            |
| infosystems.docx   | Atlassian / ISM / Jira Admin focused CV  |

Add new templates as needed. Use lowercase names with no spaces.
Reference them via --base flag: `python main.py tailor --job-id 42 --base devops`
