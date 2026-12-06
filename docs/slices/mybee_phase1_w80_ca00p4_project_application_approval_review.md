# W80-CA00P.4: Project Application Approval Review Projection

## Objective

Give the currently authorized Project committee approver the exact submitted
Project revision and immutable attachment evidence without copying private
objects into WC or exposing service-private object references to the browser.

## Implemented Boundary

- EOS exposes a service-protected, side-effect-free review display from the
  immutable current Project application revision and approval aggregate.
- The internal display is governed by a narrow JSON Schema. It is deliberately
  not added to the W70 Agent Tool OpenAPI admission because it is an installed
  service composition query, not an NSL/Agent Tool.
- WC remains the active-approver authority. AE first requires the browser
  principal to read the current WC approval gate and only then requests the EOS
  review display.
- AE projects the Project name, overview, owner, manager, company, NVT context,
  dates, currency, initial members, stage state, and attachment metadata.
- Private `object_ref` values remain inside the EOS-to-AE service response. The
  browser receives only display metadata and gate-bound content/download routes.
- Attachment bytes are opened from the existing AE private object store only
  after the gate authorization succeeds. No object, queue, or table is copied.

## Compatibility and Storage

- No database migration was introduced.
- Existing Project application, approval, WC gate, AE attachment, and object
  storage persistence remain the systems of record.
- The complete EOS OpenAPI digest remains the immutable W70 release digest
  `sha256:99f9e80bc1114077ee7d624b5e72474aad1e570bfd95cdd685f9da65f4d751c4`.
- Existing document-signoff and accounting approval review paths are unchanged.

## Verification

- focused EOS/AE approval projection regression: `171 passed`, `1 skipped`;
- contract validation: pass (`282` schemas, `322` examples, `260` negative
  examples, `10` OpenAPI documents);
- W70 signed release regression: `169 passed` with the admitted EOS OpenAPI
  digest unchanged;
- malformed Project display, cross-reference drift, absent approval, and unknown
  attachment paths fail closed;
- AE API Slice Gate: pass, product statement `96.86%`, branch `94.53%`;
- EOS Slice Gate: `2769 passed`, `78 skipped`, statement `96.68%`, branch
  `94.59%`.
