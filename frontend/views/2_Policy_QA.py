import streamlit as st

from api_client import ApiError
from components.answer_display import render_answer
from components.sidebar import get_client

client = get_client()

# Ready-made questions per role; each shows a different behaviour of the assistant.
EXAMPLES = {
    "employee": [
        "When must travel expense claims be submitted?",
        "How many days of paid annual leave do I get?",
        "Can I claim my home internet bill?",
        "What did the old travel policy say about the hotel booking deadline?",
        "Are exceptions automatically approved?",
    ],
    "auditor": [
        "Within how many working days must a disciplinary investigation be completed?",
        "What pay does an employee receive while suspended pending inquiry?",
        "Can I claim my home internet bill?",
        "When must travel expense claims be submitted?",
        "Are exceptions automatically approved?",
    ],
}
SCOPE = {
    "employee": "Answers use public policy documents only.",
    "auditor": "Answers use public and restricted policy documents.",
}

st.title("Ask a question")
st.caption(f"{SCOPE.get(client.role, '')} Every statement is linked to the document, version and section it comes from.")

history = st.session_state.setdefault("qa_history", [])

st.markdown("**Try one of these**")
picked = None
for col, question in zip(st.columns(len(EXAMPLES.get(client.role, []))), EXAMPLES.get(client.role, [])):
    if col.button(question, width="stretch", key=f"example_{question}"):
        picked = question

if history:
    if st.button("Clear conversation", icon=":material/delete_sweep:", type="tertiary"):
        history.clear()
        st.rerun()

for item in history:
    with st.chat_message("user"):
        st.markdown(item["question"])
    with st.chat_message("assistant"):
        if item.get("error"):
            st.error(item["error"])
        else:
            render_answer(item["response"], client)

question = st.chat_input("Ask about a policy…") or picked
if question:
    with st.chat_message("user"):
        st.markdown(question)
    with st.chat_message("assistant"):
        with st.spinner("Searching the policies…"):
            try:
                history.append({"question": question, "response": client.ask(question)})
            except ApiError as exc:
                if exc.status == 401:
                    raise
                history.append({"question": question, "error": exc.detail})
    st.rerun()
