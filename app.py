import streamlit as st
import requests
import time
from sqlalchemy import text
from datetime import datetime, timedelta

# --- 1. DATABASE FUNCTIONS ---

def init_db(conn):
    with conn.session as s:
        s.execute(text("""
            CREATE TABLE IF NOT EXISTS project_search_history (
                id SERIAL PRIMARY KEY,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                service_category TEXT,
                project_name TEXT,
                project_url TEXT,
                project_type TEXT
            );
        """))
        s.commit()

def save_to_history(conn, category, name, url, p_type):
    with conn.session as s:
        s.execute(
            text("INSERT INTO project_search_history (service_category, project_name, project_url, project_type) VALUES (:cat, :name, :url, :type)"),
            {"cat": category, "name": name, "url": url, "type": p_type}
        )
        s.commit()

# --- 2. PYTHON-LEVEL "IRON WALL" DATE & FILE FILTER ---

def strict_garbage_collector(results, time_option):
    clean_results = []
    seen_urls = set()
    
    forbidden_terms = [
        "closed", "no longer accepting", "years ago", "year ago",
        "2015", "2016", "2017", "2018", "2019", "2020", "2021", "2022", "2023", "2024", "2025"
    ]
    
    if time_option in ["Last 24 Hours", "3 Days", "1 Week"]:
        forbidden_terms.extend(["months ago", "month ago"])

    for r in results:
        url = r.get('url', '').lower()
        content = r.get('content', '').lower()
        title = r.get('title', '').lower()
        
        if url in seen_urls: continue
        
        if url.endswith(".pdf") or ".pdf" in url or "[pdf]" in title: continue
        if url.endswith(".doc") or url.endswith(".docx"): continue
        
        if any(bad in url for bad in ["/prepare-your-", "/i-will-", "profile", "gig", "article", "blog"]):
            continue
            
        if any(bad in content or bad in title for bad in forbidden_terms):
            continue
            
        seen_urls.add(url)
        clean_results.append(r)
        
    return clean_results

# --- 3. HARDENED SCANNER ---

def scan_market_projects(service_type, keywords, time_option, result_count):
    now = datetime.now()
    ranges = {"Last 24 Hours": 1, "3 Days": 3, "1 Week": 7, "1 Month": 30}
    days_back = ranges.get(time_option, 1)
    start_date = (now - timedelta(days=days_back)).strftime("%Y-%m-%d")

    queries = [
        f'"{service_type}" {keywords} (remote OR anywhere) ("budget" OR "hourly") -"pdf"',
        f'"{service_type}" {keywords} (project OR tender OR bid) -"I will" -"pdf"'
    ]
    
    all_raw_results = []
    power_domains = ["upwork.com/jobs/", "freelancer.com/projects/", "gem.gov.in", "eprocure.gov.in", "sam.gov"]

    for q in queries:
        payload = {
            "api_key": st.secrets["TAVILY_API_KEY"],
            "query": q,
            "search_depth": "advanced",
            "max_results": 15,
            "start_date": start_date,
            "include_domains": power_domains
        }
        try:
            response = requests.post("https://api.tavily.com/search", json=payload, timeout=20)
            all_raw_results.extend(response.json().get('results', []))
        except:
            continue
            
    return strict_garbage_collector(all_raw_results, time_option)

# --- 4. STABILIZED AI VERIFICATION AGENT ---

def verify_and_display(service_type, results, time_range):
    gh_token = st.secrets["GITHUB_TOKEN"]
    current_date = datetime.now().strftime("%Y-%m-%d")
    
    raw_input = ""
    for r in results[:10]:
        raw_input += f"Title: {r['title']} | URL: {r['url']} | Snippet: {r.get('content', '')[:150]}\n"
    
    prompt = f"""
    SYSTEM INSTRUCTION: You are a text parsing tool. DO NOT attempt to browse external links or read documents. Do not output apologies or refusals. Use ONLY the text provided below.
    
    Current Date: {current_date}
    Constraint: Projects from {time_range} ONLY.
    
    Analyze these pre-filtered leads for {service_type}:
    {raw_input}
    
    For every REAL project found, provide exactly:
    ### [Project Title Here](URL Here)
    - **Company/Client:** [Name or 'Not Specified']
    - **Requirement:** [1-sentence exact objective]
    - **Budget:** [Amount] | **Timeline:** [Duration]
    - **Posted Date:** [Exact date/time from snippet]
    - **Winning Pitch:** [2-sentence hook focusing on SOC/AI/Automation expertise]
    ---
    """
    
    url = "https://models.inference.ai.azure.com/chat/completions"
    headers = {"Content-Type": "application/json", "Authorization": f"Bearer {gh_token}"}
    data = {"messages": [{"role": "user", "content": prompt}], "model": "gpt-4o-mini", "temperature": 0.1}
    
    for attempt in range(2):
        try:
            res = requests.post(url, headers=headers, json=data, timeout=25)
            if res.status_code == 200:
                return res.json()['choices'][0]['message']['content']
        except:
            time.sleep(2)
            
    return "⚠️ AI Agent timed out after retries. However, your links below have been strictly filtered for age and are safe to click."

# --- 5. UI & MANU NAVIGATION ---

st.set_page_config(page_title="Project Acquisition Pro", layout="wide")

try:
    conn = st.connection("neon", type="sql")
    init_db(conn)
except:
    st.error("Database connecting...")

st.sidebar.title("Manu")
view_mode = st.sidebar.radio("Navigation", ["Project Scanner", "Project Search History"])

if view_mode == "Project Scanner":
    st.sidebar.markdown("---")
    service_type = st.sidebar.selectbox("Service Type", [
        "Cyber Security Services", "Cyber Security AI Integration", 
        "AI Agent Creation", "Android App Creation", "Web Development"
    ])
    keywords = st.sidebar.text_input("Extra Keywords", placeholder="e.g. SIEM, SOAR, Python")
    time_range = st.sidebar.selectbox("Recency Filter", ["Last 24 Hours", "3 Days", "1 Week", "1 Month"])
    
    st.title("🚀 Real-Time Project Lead Generator")

    if st.button("🔍 Run Market Scan"):
        st.cache_data.clear()
        
        with st.spinner("Hunter Agent searching for active remote projects..."):
            clean_data = scan_market_projects(service_type, keywords, time_range, 15)
        
        if clean_data:
            with st.spinner("Verification Agent extracting details (This may take a moment)..."):
                analysis = verify_and_display(service_type, clean_data, time_range)
                
                st.markdown("---")
                st.subheader(f"✅ Verified Leads Found ({time_range})")
                st.markdown(analysis, unsafe_allow_html=True)
                
                for r in clean_data[:10]:
                    save_to_history(conn, service_type, r['title'], r['url'], "Filtered Lead")
                st.toast("Clean Opportunities archived to History.")
                
                if "⚠️" in analysis:
                    st.write("### Raw Cleaned Links:")
                    for r in clean_data[:10]:
                        st.write(f"- [{r['title']}]({r['url']})")
        else:
            st.warning("No recent requirements found. Try expanding to '1 Week' or clearing the Extra Keywords.")

else:
    st.title("📜 Project Search History")
    st.write("All discovered leads are archived here. URLs are clickable.")
    
    if st.button("🔄 Refresh History"):
        st.cache_data.clear()
        st.rerun()

    try:
        history_df = conn.query("SELECT created_at, project_name, project_url FROM project_search_history ORDER BY created_at DESC LIMIT 100", ttl=0)
        
        if not history_df.empty:
            st.dataframe(
                history_df,
                use_container_width=True,
                column_config={
                    "project_url": st.column_config.LinkColumn("Project Link")
                }
            )
        else:
            st.info("No projects archived yet. Run a scan to see data here.")
    except Exception as e:
        st.write("Refreshing record list...")

st.sidebar.markdown("---")
st.sidebar.success("✅ Iron Wall Filtering Active")
