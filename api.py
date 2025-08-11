from fastapi import FastAPI
from pydantic import BaseModel
from langchain_core.messages import HumanMessage
from typing import List, Dict, Any

import chromadb
from sentence_transformers import SentenceTransformer

from langchain_openai import ChatOpenAI
from langgraph.graph import StateGraph, START, END
from typing import Annotated
from typing_extensions import TypedDict
from langgraph.graph.message import add_messages
from langchain_core.tools import tool
from langchain_core.messages import SystemMessage, ToolMessage, HumanMessage

from pprint import pprint
import json
from datetime import datetime
from dotenv import load_dotenv
import os

load_dotenv()
CHROMA_TOKEN = os.getenv("CHROMA_TOKEN")
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")

# ==== LOGS ====
LOG_FILE = "chat_logs.jsonl"
def save_log(question: str, answer_data: dict):
    log_entry = {
        "timestamp": datetime.utcnow().isoformat(),
        "question": question,
        "answer": answer_data["answer"],
        "sources": answer_data["sources"],
        "usage": answer_data["usage"],
    }
    with open(LOG_FILE, "a", encoding="utf-8") as f:
        f.write(json.dumps(log_entry, ensure_ascii=False) + "\n")

# ==== DB Setup ====
# client = chromadb.PersistentClient(path="chroma_data")
client = chromadb.HttpClient(
  ssl=True,
  host='api.trychroma.com',
  tenant='4f8644c7-0ff6-4e00-9d0b-101ca692f205',
  database='ALP',
  headers={
    'x-chroma-token': CHROMA_TOKEN
  }
)
collection = client.get_or_create_collection(name="alp_support")
model = SentenceTransformer("all-MiniLM-L6-v2")


# ==== LLM ====

# DEBUG HELPER
DEBUG = True # Включаем / выключаем дебаг
def debug_print(title, data=None, separator=True):
    """Helper for consistent debug prints."""
    if DEBUG:
        if separator:
            print("\n" + "=" * 70)
        print(f"[DEBUG] {title}:")
        if data is not None:
            if isinstance(data, (dict, list)):
                pprint(data, indent=2)
            else:
                print(data)
        if separator:
            print("=" * 70 + "\n")
            
# Задаем модель
deepseek_llm = ChatOpenAI(
    openai_api_base="https://openrouter.ai/api/v1",
    openai_api_key=OPENAI_API_KEY,
    model="deepseek/deepseek-chat-v3-0324:free"
)

# Создаем graph
class State(TypedDict):
    messages: Annotated[list, add_messages]
graph_builder = StateGraph(State)

# ===== TOOLS =====
@tool
def search_support_db(question: str, top_k: int = 3):
    """Search technical support database."""
    print('************** DB Call ***************')
    print(question)
    query_emb = model.encode([question]).tolist()
    results = collection.query(
        query_embeddings=query_emb,
        n_results=top_k
    )
    
    print(results)

    formatted_results = []
    for i in range(len(results["ids"][0])):
        formatted_results.append({
            "id": results["ids"][0][i],
            "score": results["distances"][0][i],
            "metadata": results["metadatas"][0][i],
            "document": results["documents"][0][i]
        })
        
    print('formatted_results')
    print(formatted_results)
    print()

    return formatted_results

tools = [search_support_db]

# ===== GRAPH STATE =====
class State(TypedDict):
    messages: Annotated[list, add_messages]
graph_builder = StateGraph(State)

# ===== BIND TOOLS to LLM =====
llm_with_tools = deepseek_llm.bind_tools(tools)

# ===== CHATBOT NODE =====
def chatbot(state: State):
    """LLM Node."""
    tool_description = """
    # Tools Available
    - search_support_db: Search technical support database.
    """
    system_msg = SystemMessage(content=tool_description)

    # Prepend system message
    messages = [system_msg] + state["messages"]
    debug_print("Messages Sent to LLM", messages)

    try:
        response = llm_with_tools.invoke(messages)
        debug_print("LLM Response", response)
    except Exception as e:
        debug_print("LLM Error", str(e))
        response = SystemMessage(content=f"Error: {str(e)}")

    return {"messages": messages + [response]}

graph_builder.add_node("chatbot", chatbot)

# ===== TOOL NODE =====
class BasicToolNode:
    """Node that executes tools requested by LLM."""

    def __init__(self, tools: list) -> None:
        self.tools_by_name = {tool.name: tool for tool in tools}
        debug_print("Registered Tools", list(self.tools_by_name.keys()))

    def __call__(self, inputs: dict):
        debug_print("Tool Node Called With", inputs)

        messages = inputs.get("messages", [])
        if not messages:
            raise ValueError("No messages found in input")

        last_message = messages[-1]
        debug_print("Last AI Message", last_message)

        outputs = []
        for tool_call in getattr(last_message, "tool_calls", []):
            try:
                debug_print(f"Invoking Tool: {tool_call['name']}", tool_call["args"])
                tool_result = self.tools_by_name[tool_call["name"]].invoke(tool_call["args"])
                outputs.append(
                    ToolMessage(
                        content=json.dumps(tool_result),
                        name=tool_call["name"],
                        tool_call_id=tool_call["id"],
                    )
                )
                debug_print(f"Tool {tool_call['name']} Output", tool_result)
            except Exception as e:
                debug_print(f"Tool {tool_call['name']} Error", str(e))
                outputs.append(
                    ToolMessage(
                        content=json.dumps({"error": str(e)}),
                        name=tool_call["name"],
                        tool_call_id=tool_call["id"],
                    )
                )

        return {"messages": outputs}


tool_node = BasicToolNode(tools=[search_support_db])
graph_builder.add_node("tools", tool_node)

# ===== CONDITIONAL ROUTING =====
def route_tools(state: State):
    """Route to tools if tool_calls exist, else end."""
    messages = state.get("messages", [])
    ai_message = messages[-1] if messages else None

    debug_print("Routing Decision - Last Message", ai_message)

    if hasattr(ai_message, "tool_calls") and ai_message.tool_calls:
        debug_print("Routing To", "tools")
        return "tools"

    debug_print("Routing To", "END")
    return END


# Add edges to graph
graph_builder.add_conditional_edges(
    "chatbot",
    route_tools,
    {"tools": "tools", END: END},
)
graph_builder.add_edge("tools", "chatbot")
graph_builder.add_edge(START, "chatbot")


# ===== BUILD GRAPH =====
graph = graph_builder.compile()

# ===== EXTRACT DATA =====
def extract_answer_data(results):
    answer_text = results[-1]['chatbot']['messages'][-1].content

    answer_tokens = results[-1]['chatbot']['messages'][-1].response_metadata
    prompt_tokens = answer_tokens['token_usage']['prompt_tokens']
    completion_tokens = answer_tokens['token_usage']['completion_tokens']
    total_tokens = answer_tokens['token_usage']['total_tokens']

    tool_messages = [msg for msg in results[-1]['chatbot']['messages'] if isinstance(msg, ToolMessage)]

    tool_message = tool_messages[-1]
    call_id = tool_message.tool_call_id
    source_info = json.loads(tool_message.content)[0]
    source_id = source_info['id']
    source_score = source_info['score']

    answer = {
        "answer": answer_text,
        "sources": [
            {
                "id": source_id,
                "score": source_score
            }
        ],
        "usage": {
            "prompt_tokens": prompt_tokens,
            "completion_tokens": completion_tokens,
            "total_tokens": total_tokens
        }
    }
    return answer



############### API ENDPOINT ###############
app = FastAPI()
# ==== Request Schema ====
class QuestionRequest(BaseModel):
    question: str

@app.post("/ask")
def ask_question(request: QuestionRequest):
    user_input = request.question
    print("User:", user_input)

    # Run the graph with user input
    results = list(graph.stream({"messages": [HumanMessage(content=user_input)]}))

    # Extract answer data
    answer_data = extract_answer_data(results)
    
    save_log(user_input, answer_data)

    return answer_data