A deviation register in the Validation module: Deviations (Minor, Major, Critical) with investigation, impact assessment, disposition and closure by someone who neither raised nor investigated them; Major and Critical ones need a root cause and a CAPA or a reason for none.
Concessions (planned deviations) approved in advance by FoaMES Quality and bounded by scope, dates and optionally a quantity; Record Use refuses a use outside those bounds, which then needs a deviation.
CAPA records with an owner, due date, implementation and an effectiveness check by someone other than the owner.
Approving a Validation Execution enters each failed result's deviation in the register, linked back to the result.
The Deviation Review report, `get_deviation_summary`, and a daily check that raises suggestions for overdue and recurring deviations, concessions ending, used up or expired in use, overdue CAPAs and effectiveness checks due.
