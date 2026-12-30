# Code signing policy / Política de firma

**Status / Estado:** releases published so far are **not signed**. The project intends to use the free code signing service for open source projects offered by SignPath Foundation. Each release states whether it is signed. / Las versiones publicadas hasta hoy **no están firmadas**; cada Release dice si lo está.

<!-- Al ser aprobados, reemplazar el párrafo de arriba por esta línea, que SignPath pide tal cual:
Free code signing provided by [SignPath.io](https://signpath.io), certificate by [SignPath Foundation](https://signpath.org)
-->

## Team roles / Roles

| Role | Member |
|---|---|
| Author, committer / Autor | Jorge ([geoneo33](https://github.com/geoneo33)), project owner / dueño del proyecto |
| Reviewer / Revisor | Jorge ([geoneo33](https://github.com/geoneo33)) |
| Approver / Aprobador | Jorge ([geoneo33](https://github.com/geoneo33)) |

Changes proposed by anyone else are reviewed before they are merged. Every signing request is approved manually by the approver. / Lo que proponga otra persona se revisa antes de aceptarlo. Cada firma se aprueba a mano.

## What is signed / Qué se firma

- Only `LlaveGLABS-<version>.exe`, built from this repository by [GitHub Actions](.github/workflows/version.yml) on GitHub-hosted runners, from a version tag. / Solo ese archivo, compilado por GitHub desde este código y una etiqueta de versión.
- It bundles unmodified third-party open source libraries, listed in [DEPENDENCIAS.md](DEPENDENCIAS.md). They are not signed separately as our own. / Incluye librerías de terceros sin modificar, que no se firman como propias.

## Privacy policy / Privacidad

This program will not transfer any information to other networked systems unless specifically requested by the user or the person installing or operating it. Details: [PRIVACIDAD.md](PRIVACIDAD.md). / El programa no envía información a otros sistemas salvo que lo pida quien lo usa.
