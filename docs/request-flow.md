# How one request is handled

From a student's message to a tracked request. The AI suggests, fixed code decides.

```mermaid
flowchart TD
    S1["1. Student asks<br/>Types a question or reports a problem"]
    S2["2. Safety gate<br/>Removes private details and limits messages"]
    S3["3. Coordinator<br/>Spots emergencies and picks the topic"]
    S4["4. Topic agent<br/>Searches only its own policy documents"]
    S5["5. Proof check<br/>Is there a current rule that answers this?"]
    S6["6. Write answer<br/>Short lines, each with its source"]
    S7["7. Checker<br/>Drops any line its source cannot back"]
    S8["8. Next step<br/>Shows the answer, Wi-Fi steps or the leave form"]
    S9["9. Action desk<br/>Checks the action is allowed"]
    S10["10. Submitted<br/>Saved, emailed and listed in My requests"]

    S1 --> S2 --> S3 --> S4 --> S5 --> S6 --> S7 --> S8 --> S9 --> S10

    S2 -.-> X2["Too many messages:<br/>asked to wait"]
    S3 -.-> X3["Emergency or off topic:<br/>fixed reply, stop"]
    S4 -.-> X4["Details missing:<br/>ask the student"]
    S5 -.-> X5["No current rule:<br/>say so and stop"]
    S7 -.-> X7["Not supported:<br/>rewrite once, else stop"]
    S8 -.-> X8["Only a question:<br/>ends here"]
    S9 -.-> X9["Not allowed:<br/>nothing is submitted"]

    classDef stop fill:#fde7e5,stroke:#e8b4b0,color:#2b231e
    classDef ask fill:#fbf0d3,stroke:#e3cf95,color:#2b231e
    classDef done fill:#c44a0b,stroke:#c44a0b,color:#ffffff
    class X2,X3,X5,X7,X9 stop
    class X4,X8 ask
    class S10 done
```

## The steps

| # | Step | What happens | Runs on | Where it can stop |
|---|---|---|---|---|
| 1 | Student asks | Types a question or reports a problem | Web app (React) | |
| 2 | Safety gate | Phone numbers, ID numbers and passwords are removed, and messages are counted | Server (FastAPI) | Too many messages. Emergencies are never held back |
| 3 | Coordinator | Spots emergencies and picks one of five topics | AI model (Groq) and fixed rules | Emergency, or not a campus topic |
| 4 | Topic agent | Searches only its own policy documents | Pinecone and Neo4j | Details are missing, so it asks |
| 5 | Proof check | Looks for a current rule that answers the message | Fixed code | No rule found, even after a second search |
| 6 | Write answer | Writes short lines, each with its source | AI model (Groq) | |
| 7 | Checker | Removes any line the source does not support | Code and a second AI check | Still unsupported after one rewrite |
| 8 | Next step | Shows the answer, the Wi-Fi steps or the leave form | Fixed code | It was only a question |
| 9 | Action desk | Checks that the action is allowed | Fixed code | Not allowed, so nothing is submitted |
| 10 | Submitted | Saves the request, sends the email and lists it in My requests | Supabase and n8n | |

Follow-up replies, such as a filled leave form or whether the Wi-Fi steps worked, go straight to step 8.

A submitted request is not an approval, and it does not mean the problem is fixed.
