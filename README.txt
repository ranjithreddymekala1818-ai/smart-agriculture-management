AGRISMART - SMART AGRICULTURE MANAGEMENT SYSTEM
================================================

REQUIREMENTS
- Windows 10/11
- Python 3.10 or newer
- VS Code (recommended)

INSTALL AND RUN
1. Extract the ZIP file.
2. Open the extracted Smart_Agriculture_Enhanced folder in VS Code.
3. Open Terminal > New Terminal.
4. (Recommended) Create a virtual environment:
      python -m venv .venv
      .venv\Scripts\activate
5. Install dependencies:
      python -m pip install -r requirements.txt
6. Start the website:
      python app.py
7. Open this address in your browser:
      http://127.0.0.1:5000
8. Select Create an account and register as a farmer.

FEATURES
- Farmer registration, login and profile
- Individual farmer accounts and protected records
- Dashboard with database-backed summary
- Farm records: add, view, delete and CSV export
- Soil pH, NPK test values, soil moisture and soil temperature
- Climate log: air temperature, humidity, rainfall, wind and weather
- Plant health, leaf condition, pest status and disease symptom notes
- Crop growth stage tracking from seed preparation to post-harvest
- Daily farm activity planner with Pending / In progress / Completed status
- Rule-based educational farm suggestions
- Monitoring CSV export
- SQLite database created automatically

DATABASE AND FUTURE UPDATES
- Data is stored in agriculture.db in this project folder.
- Keep a backup copy of agriculture.db before replacing or changing project files.
- The app creates new tables automatically and preserves existing users and farm_records.
- Routes and database logic are in app.py; page designs are in templates; styling is in static/css/style.css; small browser behaviour is in static/js/app.js.
- To stop the server, press CTRL+C in the terminal.
- To restart, run: python app.py

IMPORTANT DATA NOTES
- Soil and climate readings are entered manually by the farmer. No sensor hardware is assumed.
- Weather is not fetched live. The weather field records what the farmer observes or obtains elsewhere.
- NPK values should use the units shown on the user's soil laboratory report; units differ by test method.
- Suggestions are basic educational rules, not crop-specific diagnosis or professional agronomy advice.
- Do not apply fertilizer, lime or pesticides only from the app's general tips. Use soil test results, product labels and local agriculture/KVK advice.

SECURITY BEFORE PUBLIC DEPLOYMENT
- Set a long random SECRET_KEY environment variable.
- Use HTTPS and a production WSGI server; Flask's built-in server is for local development only.
- Add CSRF protection and configure backups before exposing the app publicly.
