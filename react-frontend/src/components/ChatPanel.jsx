import React, { useState, useRef, useEffect } from 'react';
import { sendChatMessage } from '../services/api';

export default function ChatPanel({ context }) {
  const [messages, setMessages] = useState([
    { role: 'assistant', text: 'Hi! I am your maglev physics assistant. Run the model first, then ask me questions — I will have full context of your current simulation state.' }
  ]);
  const [input, setInput] = useState('');
  const [loading, setLoading] = useState(false);
  const scrollRef = useRef(null);

  useEffect(() => {
    if (scrollRef.current) scrollRef.current.scrollTop = scrollRef.current.scrollHeight;
  }, [messages, loading]);

  const handleSend = async () => {
    if (!input.trim() || loading) return;
    const msg = input.trim();
    setMessages(prev => [...prev, { role: 'user', text: msg }]);
    setInput('');
    setLoading(true);

    try {
      const resp = await sendChatMessage(msg, context);
      setMessages(prev => [...prev, { role: 'assistant', text: resp.reply || resp.detail || 'No response' }]);
    } catch (e) {
      setMessages(prev => [...prev, { role: 'assistant', text: 'Could not reach the API. Ensure it is running on localhost:8000.' }]);
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="chart-card" style={{ marginTop: 24 }}>
      <div className="card-title" style={{ display: 'flex', justifyContent: 'space-between', border: 'none' }}>
        <span>AI Physics Assistant</span>
        <span style={{ fontSize: 12, color: '#64748b', fontWeight: 400 }}>powered by Claude</span>
      </div>
      <div className="chat-messages" ref={scrollRef}>
        {messages.map((m, i) => (
          <div key={i} className={`msg ${m.role}`}>
            <div style={{ fontSize: 10, color: '#64748b', marginBottom: 4, letterSpacing: '0.05em' }}>{m.role.toUpperCase()}</div>
            <div>{m.text}</div>
          </div>
        ))}
        {loading && (
          <div className="msg assistant">
            <div style={{ fontSize: 10, color: '#64748b', marginBottom: 4 }}>ASSISTANT</div>
            <div style={{ color: '#94a3b8' }}>Thinking...</div>
          </div>
        )}
      </div>
      <div className="chat-input-row">
        <input 
          className="chat-input" 
          value={input} 
          onChange={e => setInput(e.target.value)} 
          placeholder="Ask about the physics, parameters, or results..."
          onKeyDown={e => e.key === 'Enter' && handleSend()}
        />
        <button className="chat-send" onClick={handleSend} disabled={loading}>SEND →</button>
      </div>
    </div>
  );
}
