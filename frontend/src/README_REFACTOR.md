# Frontend structure

```
src/
  App.js                      patients list -> new patient -> patient profile
  services/api.js             ALL network calls + URL builders (REACT_APP_API_URL, default http://127.0.0.1:8000)
  utils/                      format helpers, upload pre-check, useAsync (loading/error state)
  components/
    Header/                   brand + real /health status
    Patients/                 PatientsPage (search), NewPatient (duplicate confirm), PatientForm (create/edit)
    Profile/                  PatientProfile (tabs) + Overview, Timeline, Files, Analyses, X-ray, Drugs,
                              Evidence (+SourceModal), Changes, Chat tabs
    Analysis/                 XrayPanel (6 pipeline stages, scores, Grad-CAM compare), DrugList (grouped by status)
    Report/                   ReportDisplay (saved report + PDF download)
    common/                   Loading / ErrorBox / Empty / Badge / Card
  ui.css                      shared primitives (.scroll-region, .card, .badge ...)
  tests/                      Jest + React Testing Library (fetch is mocked with realistic payloads)
```

Rules: no business logic in the UI (the backend validates, compares, normalizes and answers); every
long list uses `.scroll-region` (max-height + overflow-y); every data view has loading, empty and error states.

Removed: PatientWizard, PatientDashboard, PatientForm (old), AnalysisProgress, MedicalQuestion.

Commands: `npm install`, `npm start`, `CI=true npm test -- --watchAll=false`, `npm run build`.
