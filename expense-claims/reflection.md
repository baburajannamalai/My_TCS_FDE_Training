# Reflection

- **Least certain results:** Claims whose free-text descriptions do not clearly identify attendee
  names, hotel nights, parking days, flight class/duration, or a per-diem amount. The app uses
  conservative parsing and routes missing required details to `needs_info`, but a human should
  verify the inferred category and supporting documents.
- **Code-enforced rule:** Currency conversion, rounding, policy order, and the final amount are
  calculated and validated in Python rather than entrusted to the model. I kept this in code from
  the start, so I did not run a prompt-only arithmetic comparison.
- **Before employee-facing automation:** Require a human approval step, verify uploaded receipts and
  approvals rather than relying on claim text, review privacy and retention controls, and run a
  larger adversarial test set with finance sign-off. The current draft reply is never sent
  automatically.
