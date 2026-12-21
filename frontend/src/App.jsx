import { useState, useEffect, useRef } from 'react';
import {
  Radio, MessageSquare, Trophy, Sparkles, Send, Mic, LogOut,
  User, RefreshCw, AlertCircle, CheckCircle2, ShieldAlert
} from 'lucide-react';

const API_URL = (import.meta.env.VITE_API_URL || 'https://krikbuzz-live-api.onrender.com').replace(/\/$/, '');
const WS_URL = (import.meta.env.VITE_WS_URL || 'wss://krikbuzz-live-api.onrender.com').replace(/\/$/, '');

const MATCH_ID = 'demo';

export default function App() {
  const [token, setToken] = useState(() => localStorage.getItem('kb_token') || '');
  const [user, setUser] = useState(() => {
    try { return JSON.parse(localStorage.getItem('kb_user') || 'null'); } catch { return null; }
  });
  const [showAuth, setShowAuth] = useState(false);
  const [authMode, setAuthMode] = useState('login');
  const [authForm, setAuthForm] = useState({ name: '', email: '', password: '' });
  const [authError, setAuthError] = useState('');

  const [tab, setTab] = useState('balls');
  const [match, setMatch] = useState(null);
  const [balls, setBalls] = useState([]);
  const [wsStatus, setWsStatus] = useState('connecting');
  const lastSeqRef = useRef(0);
  const wsRef = useRef(null);

  // Predictions & Leaderboard
  const [predOver, setPredOver] = useState(1);
  const [predBucket, setPredBucket] = useState('6-10');
  const [predMsg, setPredMsg] = useState('');
  const [leaderboard, setLeaderboard] = useState([]);

  // Chat
  const [chatMsgs, setChatMsgs] = useState([]);
  const [chatText, setChatText] = useState('');
  const [chatError, setChatError] = useState('');

  // Ask the Match + Voice
  const [question, setQuestion] = useState('');
  const [answer, setAnswer] = useState('');
  const [asking, setAsking] = useState(false);
  const [listening, setListening] = useState(false);

  const fetchMatch = async () => {
    try {
      const res = await fetch(`${API_URL}/api/matches`);
      const data = await res.json();
      const m = data.matches?.find((x) => x.id === MATCH_ID);
      if (m) {
        setMatch(m);
        const currentOver = Math.floor((m.scoreboard?.legal_balls || 0) / 6) + 1;
        setPredOver(Math.min(currentOver + 1, m.max_overs));
      }
    } catch (e) {
      console.error('Match fetch failed:', e);
    }
  };

  const fetchLeaderboard = async () => {
    try {
      const res = await fetch(`${API_URL}/api/matches/${MATCH_ID}/leaderboard`);
      const data = await res.json();
      setLeaderboard(data.leaderboard || []);
    } catch {}
  };

  const fetchChat = async () => {
    try {
      const res = await fetch(`${API_URL}/api/matches/${MATCH_ID}/chat`);
      const data = await res.json();
      setChatMsgs(data.messages || []);
    } catch {}
  };

  useEffect(() => {
    fetchMatch();
    fetchLeaderboard();
    fetchChat();
  }, []);

  // WebSocket with Reconnect Replay (tracks lastSeqRef)
  useEffect(() => {
    let reconnectTimer;
    let isMounted = true;

    const connect = () => {
      if (!isMounted) return;
      setWsStatus('connecting');
      const socket = new WebSocket(`${WS_URL}/ws?matchId=${MATCH_ID}&since=${lastSeqRef.current}`);
      wsRef.current = socket;

      socket.onopen = () => {
        if (isMounted) setWsStatus('live');
      };

      socket.onmessage = (event) => {
        const data = JSON.parse(event.data);
        if (data.type === 'ball') {
          if (data.seq > lastSeqRef.current) {
            lastSeqRef.current = data.seq;
          }
          setBalls((prev) => {
            if (prev.some((b) => b.seq === data.seq)) return prev;
            return [data, ...prev].slice(0, 60);
          });
          if (data.scoreboard) {
            setMatch((prev) => prev ? { ...prev, scoreboard: data.scoreboard } : prev);
          } else {
            fetchMatch();
          }
        } else if (data.type === 'chat') {
          setChatMsgs((prev) => {
            if (prev.some((m) => m.id === data.id)) return prev;
            return [...prev, data].slice(-50);
          });
        }
      };

      socket.onclose = () => {
        if (!isMounted) return;
        setWsStatus('reconnecting');
        reconnectTimer = setTimeout(connect, 2000);
      };

      socket.onerror = () => socket.close();
    };

    connect();
    return () => {
      isMounted = false;
      clearTimeout(reconnectTimer);
      wsRef.current?.close();
    };
  }, []);

  const handleAuth = async (e) => {
    e.preventDefault();
    setAuthError('');
    const endpoint = authMode === 'login' ? '/api/auth/login' : '/api/auth/signup';
    try {
      const res = await fetch(`${API_URL}${endpoint}`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(authForm),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'Authentication failed');
      setToken(data.token);
      setUser(data.user);
      localStorage.setItem('kb_token', data.token);
      localStorage.setItem('kb_user', JSON.stringify(data.user));
      setShowAuth(false);
      setAuthForm({ name: '', email: '', password: '' });
    } catch (err) {
      setAuthError(err.message);
    }
  };

  const logout = () => {
    setToken('');
    setUser(null);
    localStorage.removeItem('kb_token');
    localStorage.removeItem('kb_user');
  };

  const submitPrediction = async (e) => {
    e.preventDefault();
    if (!token) return setShowAuth(true);
    setPredMsg('');
    try {
      const res = await fetch(`${API_URL}/api/matches/${MATCH_ID}/predictions`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          Authorization: `Bearer ${token}`,
        },
        body: JSON.stringify({ innings: 1, over: Number(predOver), bucket: predBucket }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'Could not save prediction');
      setPredMsg(`Saved! Over ${predOver}: ${predBucket} runs`);
      fetchLeaderboard();
    } catch (err) {
      setPredMsg(`Error: ${err.message}`);
    }
  };

  const sendChat = async (e) => {
    e.preventDefault();
    if (!token) return setShowAuth(true);
    if (!chatText.trim()) return;
    setChatError('');
    try {
      const res = await fetch(`${API_URL}/api/matches/${MATCH_ID}/chat`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          Authorization: `Bearer ${token}`,
        },
        body: JSON.stringify({ text: chatText.trim() }),
      });
      const data = await res.json();
      if (!res.ok) {
        setChatError(data.detail || 'Message rejected');
        return;
      }
      setChatText('');
    } catch {
      setChatError('Network error sending message');
    }
  };

  const askMatch = async (e) => {
    e?.preventDefault();
    if (!question.trim()) return;
    setAsking(true);
    setAnswer('');
    try {
      const res = await fetch(`${API_URL}/api/matches/${MATCH_ID}/ask`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ question: question.trim() }),
      });
      const data = await res.json();
      setAnswer(data.answer || 'No answer available.');
    } catch {
      setAnswer('Failed to reach AI assistant.');
    } finally {
      setAsking(false);
    }
  };

  const startVoice = () => {
    const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!SpeechRecognition) {
      setAnswer('Voice input is not supported in this browser (try Chrome/Edge).');
      return;
    }
    const recognition = new SpeechRecognition();
    recognition.lang = 'en-IN';
    recognition.onstart = () => setListening(true);
    recognition.onend = () => setListening(false);
    recognition.onresult = (e) => {
      const spoken = e.results[0][0].transcript;
      setQuestion(spoken);
    };
    recognition.start();
  };

  const sb = match?.scoreboard;

  return (
    <div className="min-h-screen bg-slate-950 text-slate-100 flex flex-col">
      {/* Header */}
      <header className="sticky top-0 z-20 bg-slate-900/95 backdrop-blur border-b border-slate-800 px-4 py-3">
        <div className="max-w-3xl mx-auto flex items-center justify-between">
          <div className="flex items-center gap-2">
            <Radio className="w-5 h-5 text-emerald-400 animate-pulse" aria-hidden="true" />
            <h1 className="font-bold text-lg tracking-tight">Krikbuzz Live</h1>
            <span className={`text-xs px-2 py-0.5 rounded-full font-medium ${
              wsStatus === 'live' ? 'bg-emerald-500/20 text-emerald-300' : 'bg-amber-500/20 text-amber-300'
            }`}>
              {wsStatus === 'live' ? 'LIVE' : wsStatus}
            </span>
          </div>
          {user ? (
            <div className="flex items-center gap-2 text-sm">
              <span className="text-slate-300 hidden sm:inline">{user.name}</span>
              <button onClick={logout} aria-label="Log out" className="p-1.5 rounded-lg bg-slate-800 hover:bg-slate-700">
                <LogOut className="w-4 h-4" />
              </button>
            </div>
          ) : (
            <button
              onClick={() => setShowAuth(true)}
              className="flex items-center gap-1.5 text-sm bg-emerald-600 hover:bg-emerald-500 px-3 py-1.5 rounded-lg font-medium"
            >
              <User className="w-4 h-4" /> Login
            </button>
          )}
        </div>
      </header>

      <main className="flex-1 max-w-3xl w-full mx-auto px-4 py-4 space-y-4">
        {/* Live Scoreboard Card */}
        <section aria-label="Live scoreboard" className="bg-gradient-to-br from-slate-900 to-slate-800 border border-slate-700/70 rounded-2xl p-4 shadow-lg">
          <div className="flex items-center justify-between text-xs text-slate-400 mb-2">
            <span>{match ? `${match.team_a} vs ${match.team_b}` : 'Loading match...'}</span>
            <span>Demo Match · 5 Overs</span>
          </div>
          {sb ? (
            <div className="flex items-end justify-between">
              <div>
                <div className="text-4xl font-extrabold tracking-tight tabular-nums">
                  {sb.runs}/{sb.wickets}
                </div>
                <div className="text-sm text-slate-300 mt-1">
                  Overs <span className="font-semibold text-white">{sb.overs}</span>
                  {' · '}CRR <span className="font-semibold text-emerald-400">{sb.run_rate}</span>
                </div>
              </div>
              <div className="text-right text-xs text-slate-400">
                <div>Seq #{sb.last_seq}</div>
                <div className="text-emerald-400 mt-0.5">{balls[0]?.batter ? `${balls[0].batter} batting` : 'Waiting...'}</div>
              </div>
            </div>
          ) : (
            <div className="flex items-center gap-2 text-slate-400 text-sm py-3">
              <RefreshCw className="w-4 h-4 animate-spin" /> Loading live score...
            </div>
          )}
        </section>

        {/* Tabs */}
        <nav role="tablist" className="grid grid-cols-4 gap-1 bg-slate-900 p-1 rounded-xl border border-slate-800">
          {[
            { id: 'balls', label: 'Feed', icon: Radio },
            { id: 'predict', label: 'Predict', icon: Trophy },
            { id: 'chat', label: 'Chat', icon: MessageSquare },
            { id: 'ask', label: 'Ask AI', icon: Sparkles },
          ].map(({ id, label, icon: Icon }) => (
            <button
              key={id}
              role="tab"
              aria-selected={tab === id}
              onClick={() => {
                setTab(id);
                if (id === 'predict') fetchLeaderboard();
              }}
              className={`flex items-center justify-center gap-1.5 py-2 rounded-lg text-xs sm:text-sm font-medium transition ${
                tab === id ? 'bg-emerald-600 text-white' : 'text-slate-400 hover:text-white'
              }`}
            >
              <Icon className="w-4 h-4" /> {label}
            </button>
          ))}
        </nav>

        {/* Tab Content */}
        {tab === 'balls' && (
          <section className="space-y-2" aria-label="Ball by ball feed">
            {balls.length === 0 ? (
              <div className="text-center text-slate-400 py-8 bg-slate-900/50 rounded-xl border border-slate-800">
                Waiting for the next delivery...
              </div>
            ) : (
              balls.map((b) => (
                <div key={b.seq} className="flex items-start gap-3 bg-slate-900 border border-slate-800 rounded-xl p-3">
                  <div className={`w-9 h-9 shrink-0 rounded-full flex items-center justify-center font-bold text-sm ${
                    b.is_wicket ? 'bg-red-500/20 text-red-400 border border-red-500/40'
                      : b.runs === 6 ? 'bg-purple-500/20 text-purple-300 border border-purple-500/40'
                      : b.runs === 4 ? 'bg-emerald-500/20 text-emerald-300 border border-emerald-500/40'
                      : 'bg-slate-800 text-slate-200'
                  }`}>
                    {b.is_wicket ? 'W' : b.extra_type !== 'none' ? b.extra_type[0].toUpperCase() : b.runs}
                  </div>
                  <div className="flex-1 min-w-0">
                    <div className="flex items-center justify-between text-xs text-slate-400">
                      <span className="font-semibold text-slate-200">
                        Over {b.over_num}.{b.ball_in_over} · {b.batter}
                      </span>
                      <span>#{b.seq}</span>
                    </div>
                    <p className="text-sm text-slate-300 mt-0.5">{b.commentary}</p>
                  </div>
                </div>
              ))
            )}
          </section>
        )}

        {tab === 'predict' && (
          <section className="space-y-4">
            <form onSubmit={submitPrediction} className="bg-slate-900 border border-slate-800 rounded-xl p-4 space-y-3">
              <h2 className="font-semibold text-sm">Predict Runs in Over</h2>
              <div className="grid grid-cols-2 gap-3">
                <label className="text-xs text-slate-400 space-y-1">
                  <span>Over #</span>
                  <input
                    type="number" min="1" max="5" value={predOver}
                    onChange={(e) => setPredOver(e.target.value)}
                    className="w-full bg-slate-800 border border-slate-700 rounded-lg px-3 py-2 text-white text-sm"
                  />
                </label>
                <label className="text-xs text-slate-400 space-y-1">
                  <span>Runs Bucket</span>
                  <select
                    value={predBucket} onChange={(e) => setPredBucket(e.target.value)}
                    className="w-full bg-slate-800 border border-slate-700 rounded-lg px-3 py-2 text-white text-sm"
                  >
                    <option value="0-5">0-5 runs</option>
                    <option value="6-10">6-10 runs</option>
                    <option value="11+">11+ runs</option>
                  </select>
                </label>
              </div>
              <button type="submit" className="w-full bg-emerald-600 hover:bg-emerald-500 py-2 rounded-lg text-sm font-medium">
                {user ? 'Lock Prediction' : 'Login to Predict'}
              </button>
              {predMsg && (
                <div className={`text-xs flex items-center gap-1.5 ${predMsg.startsWith('Error') ? 'text-red-400' : 'text-emerald-400'}`}>
                  {predMsg.startsWith('Error') ? <AlertCircle className="w-4 h-4" /> : <CheckCircle2 className="w-4 h-4" />}
                  {predMsg}
                </div>
              )}
            </form>

            <div className="bg-slate-900 border border-slate-800 rounded-xl p-4">
              <div className="flex items-center justify-between mb-3">
                <h2 className="font-semibold text-sm flex items-center gap-1.5">
                  <Trophy className="w-4 h-4 text-amber-400" /> Leaderboard
                </h2>
                <button onClick={fetchLeaderboard} className="text-xs text-emerald-400 hover:underline">Refresh</button>
              </div>
              {leaderboard.length === 0 ? (
                <p className="text-xs text-slate-400">No predictions scored yet. Be the first!</p>
              ) : (
                <div className="space-y-2">
                  {leaderboard.map((row, idx) => (
                    <div key={row.user_id} className="flex items-center justify-between bg-slate-800/60 rounded-lg px-3 py-2 text-sm">
                      <span><strong className="text-amber-400 mr-2">#{idx + 1}</strong>{row.name}</span>
                      <span className="font-bold text-emerald-400">{row.score} pts</span>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </section>
        )}

        {tab === 'chat' && (
          <section className="bg-slate-900 border border-slate-800 rounded-xl p-4 flex flex-col h-[420px]">
            <div className="flex-1 overflow-y-auto space-y-2 pr-1">
              {chatMsgs.length === 0 ? (
                <p className="text-center text-xs text-slate-500 mt-10">No messages yet. Say hi!</p>
              ) : (
                chatMsgs.map((m) => (
                  <div key={m.id} className="bg-slate-800/70 rounded-lg px-3 py-2 text-sm">
                    <span className="font-semibold text-emerald-400 mr-2">{m.user_name}:</span>
                    <span className="text-slate-200">{m.text}</span>
                  </div>
                ))
              )}
            </div>
            {chatError && (
              <div className="mt-2 text-xs text-red-400 flex items-center gap-1.5 bg-red-500/10 border border-red-500/30 rounded-lg px-2.5 py-1.5">
                <ShieldAlert className="w-4 h-4 shrink-0" /> {chatError}
              </div>
            )}
            <form onSubmit={sendChat} className="mt-3 flex gap-2">
              <input
                type="text" value={chatText} onChange={(e) => setChatText(e.target.value)}
                placeholder={user ? 'Type a message (moderated)...' : 'Login to join fan chat...'}
                className="flex-1 bg-slate-800 border border-slate-700 rounded-lg px-3 py-2 text-sm text-white"
              />
              <button type="submit" aria-label="Send message" className="bg-emerald-600 hover:bg-emerald-500 px-3 py-2 rounded-lg">
                <Send className="w-4 h-4" />
              </button>
            </form>
          </section>
        )}

        {tab === 'ask' && (
          <section className="bg-slate-900 border border-slate-800 rounded-xl p-4 space-y-4">
            <div>
              <h2 className="font-semibold text-sm flex items-center gap-1.5">
                <Sparkles className="w-4 h-4 text-purple-400" /> Ask the Match (Grounded AI)
              </h2>
              <p className="text-xs text-slate-400 mt-1">
                Try: "Who is the top scorer?", "Current run rate?", or "Who has the most wickets?"
              </p>
            </div>
            <form onSubmit={askMatch} className="flex gap-2">
              <input
                type="text" value={question} onChange={(e) => setQuestion(e.target.value)}
                placeholder="Ask a question about this match..."
                className="flex-1 bg-slate-800 border border-slate-700 rounded-lg px-3 py-2 text-sm text-white"
              />
              <button
                type="button" onClick={startVoice} aria-label="Voice question"
                className={`px-3 py-2 rounded-lg border border-slate-700 ${listening ? 'bg-red-600 text-white' : 'bg-slate-800 text-slate-300'}`}
              >
                <Mic className="w-4 h-4" />
              </button>
              <button type="submit" disabled={asking} className="bg-purple-600 hover:bg-purple-500 px-4 py-2 rounded-lg text-sm font-medium disabled:opacity-50">
                {asking ? '...' : 'Ask'}
              </button>
            </form>
            {answer && (
              <div className="bg-slate-800/80 border border-purple-500/30 rounded-xl p-3 text-sm text-slate-200 leading-relaxed">
                {answer}
              </div>
            )}
          </section>
        )}
      </main>

      {/* Auth Modal */}
      {showAuth && (
        <div className="fixed inset-0 z-50 bg-black/70 flex items-center justify-center p-4" role="dialog" aria-modal="true">
          <div className="bg-slate-900 border border-slate-700 rounded-2xl w-full max-w-sm p-5 space-y-4">
            <div className="flex items-center justify-between">
              <h2 className="font-bold text-lg">{authMode === 'login' ? 'Login' : 'Sign Up'}</h2>
              <button onClick={() => setShowAuth(false)} className="text-slate-400 hover:text-white text-sm">Close</button>
            </div>
            <form onSubmit={handleAuth} className="space-y-3">
              {authMode === 'signup' && (
                <input
                  type="text" required placeholder="Full Name"
                  value={authForm.name} onChange={(e) => setAuthForm({ ...authForm, name: e.target.value })}
                  className="w-full bg-slate-800 border border-slate-700 rounded-lg px-3 py-2 text-sm"
                />
              )}
              <input
                type="email" required placeholder="Email"
                value={authForm.email} onChange={(e) => setAuthForm({ ...authForm, email: e.target.value })}
                className="w-full bg-slate-800 border border-slate-700 rounded-lg px-3 py-2 text-sm"
              />
              <input
                type="password" required placeholder="Password"
                value={authForm.password} onChange={(e) => setAuthForm({ ...authForm, password: e.target.value })}
                className="w-full bg-slate-800 border border-slate-700 rounded-lg px-3 py-2 text-sm"
              />
              {authError && <p className="text-xs text-red-400">{authError}</p>}
              <button type="submit" className="w-full bg-emerald-600 hover:bg-emerald-500 py-2 rounded-lg text-sm font-medium">
                {authMode === 'login' ? 'Login' : 'Create Account'}
              </button>
            </form>
            <button
              onClick={() => { setAuthMode(authMode === 'login' ? 'signup' : 'login'); setAuthError(''); }}
              className="w-full text-xs text-slate-400 hover:text-white"
            >
              {authMode === 'login' ? "Don't have an account? Sign up" : 'Already have an account? Login'}
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
