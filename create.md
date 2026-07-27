Act as a Senior Backend Engineer. I need you to create a backend endpoint/function for my app "FrameNote" that handles "Project Creation." 

### Stack Requirements:
- Language/Framework: [Python/FastAPI]
- AI Integration: Use the official up-to-date Google GenAI SDK (npm: `@google/genai` or pip: `google-genai`) to interface with the Gemini API. Do NOT use the legacy generativeai package.
- AI Model: `gemini-2.5-flash` (or `gemini-3.5-flash` if preferred) for optimal speed and cost-effectiveness.

### Feature Workflow:
When a user creates a new project, they provide a project title, a target objective, and optionally upload a seed file (like a brief document or video concept notes). The backend must:
1. Accept the project details (Title, Objective, Optional files).
2. Initialize the Google GenAI client using a valid `GEMINI_API_KEY` environment variable.
3. Pass the user's project objective and context to the Gemini model.
4. Prompt the model to generate a structured project kickoff strategy. The response from the AI must include:
   - A concise summary of the project scope.
   - A list of the first 3 recommended actionable "milestones" or next steps.
   - Suggested tags or categories for the project.
5. Force a Structured Output: Use the SDK's schema features to guarantee the Gemini model returns clean JSON matching this exact structure so it doesn't break our database insertion.
6. [Optional] Save the project details and the AI-generated kickoff data to our database.

### Expected Output:
Provide the fully commented controller code, the proper SDK import statements, the JSON schema definition for the structured output, and proper error handling for when the Gemini API drops or rate-limits.