# Normas para colaborar

Somos pocos y nos fiamos entre nosotros, así que GitHub no bloquea nada: estas normas funcionan porque todos las respetamos.

## 1. Nunca se sube directamente a `main`
`main` tiene que funcionar siempre. Todo cambio entra mediante un Pull Request (PR).

## 2. Flujo de trabajo
1. Actualiza `main`: `git switch main && git pull`
2. Crea una rama con tu nombre y el tema: `git switch -c tu-usuario/tema`
   (por ejemplo `akinagr86/volcado-uart`).
3. Haz commits pequeños con mensajes claros.
4. Sube la rama (`git push -u origin tu-usuario/tema`) y abre un PR.
5. **Otra persona** revisa y aprueba el PR. Nadie fusiona su propio PR sin la aprobación de otro.
6. Lo fusiona quien abrió el PR, con **Squash and merge**, la única opción activada. La rama se borra sola.

## 3. Prohibido
- `git push --force` a `main`.
- Reescribir el historial de ramas que usan otros.
- Subir volcados del firmware o binarios (`.bin`, `.img`, `.zip`…). Pesan mucho y tienen copyright, así que se comparten fuera de git. `.gitignore` ya los excluye.
- Subir claves, contraseñas o datos personales (VIN, números de serie de tu radio).

## 4. Documentación
- Antes de proponer un parche, apunta en `docs/` el modelo, la versión del firmware y la región de tu radio.
- Si pruebas algo en el coche, indica en el PR qué probaste y qué pasó, también si salió mal.

## 5. Seguridad
Antes de flashear nada, guarda un volcado completo del original. No flashees un parche que nadie más haya revisado.
