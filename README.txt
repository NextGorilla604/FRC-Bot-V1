FRC PACKS AGENT — PRACTICE NAVIGATION UPDATE

WHAT THIS VERSION DOES
- Uses the dedicated persistent Chrome profile in browser_profile_persistent.
- Reads visible page text and available buttons/links.
- Sends page text to Ollama and stores observations/analysis in SQLite.
- Can automatically try to navigate Battle -> Bot Match -> Favorable.
- Stops at the practice setup and reports what it sees.

SAFETY LIMITS
This build does NOT start a match or click Ready/Start. It does not enter Ranked,
purchase/open packs, scrap cards, or spend resources. The exact battle-round controls
and rules have not yet been mapped, so match automation is not implemented yet.

INSTALL
1. Close the agent and its Chrome window.
2. Extract this ZIP into the existing FRC_Packs_Agent folder, replacing agent.py.
3. Keep your .env, data folder, and browser_profile_persistent folder.
4. Run run_agent.bat (or the included run_practice.bat).
5. Choose 1 to automatically navigate toward practice setup.
6. Send the printed PAGE TEXT and VISIBLE CONTROLS back for the next development step.

The agent may retain the existing database. The startup migration adds missing notes
columns and provides a default category without deleting saved observations.
