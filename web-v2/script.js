let isTyping = false;

async function sendQuery() {
  const input = document.getElementById("user-input");
  const message = input.value.trim();
  if (!message || isTyping) return;

  // Add user message
  appendMessage(message, "user");
  input.value = "";

  // Show typing indicator
  showTypingIndicator();

  try {
    const response = await fetch("http://localhost:8000/ask", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ query: message }),
    });
    
    if (!response.ok) {
      throw new Error(`HTTP error! status: ${response.status}`);
    }
    
    const data = await response.json();
    
    // Remove typing indicator and add bot response
    hideTypingIndicator();
    appendMessage(data.response, "bot", data.intent);
    
  } catch (error) {
    hideTypingIndicator();
    appendMessage("Sorry, I'm having trouble connecting to the server. Please try again later.", "bot");
    console.error('Error:', error);
  }
}

function appendMessage(text, sender, intent = null) {
  const chatBox = document.getElementById("chat-box");
  
  // Remove empty state if it exists
  const emptyState = chatBox.querySelector('.empty-state');
  if (emptyState) {
    emptyState.remove();
  }
  
  const messageDiv = document.createElement("div");
  messageDiv.className = `message ${sender}-message`;
  
  if (sender === "bot") {
    // Enhanced bot message with intent and link handling
    let formattedText = linkify(text);
    formattedText = formatBotMessage(formattedText);
    messageDiv.innerHTML = formattedText;
    
  } else {
    messageDiv.textContent = text;
  }
  
  chatBox.appendChild(messageDiv);
  chatBox.scrollTop = chatBox.scrollHeight;
}

function formatBotMessage(text) {
  // Handle file links specially
  return text.replace(/([^:\n]+):\s*(http[s]?:\/\/[^\s]+)/g, (match, filename, url) => {
    return `<div class="file-download">
      <span class="file-name">📄 ${filename.trim()}</span>
      <a href="${url}" target="_blank" class="download-link">Download File</a>
    </div>`;
  });
}

// Auto-linkify URLs in text
function linkify(text) {
  return text.replace(/(http[s]?:\/\/[^\s]+)/g, '<a href="$1" target="_blank">$1</a>');
}

function showTypingIndicator() {
  if (isTyping) return;
  
  isTyping = true;
  const chatBox = document.getElementById("chat-box");
  const typingDiv = document.createElement("div");
  typingDiv.className = "typing-indicator";
  typingDiv.id = "typing-indicator";
  typingDiv.innerHTML = `
    <div class="typing-dots">
      <span></span>
      <span></span>
      <span></span>
    </div>
  `;
  chatBox.appendChild(typingDiv);
  chatBox.scrollTop = chatBox.scrollHeight;
}

function hideTypingIndicator() {
  isTyping = false;
  const typingIndicator = document.getElementById("typing-indicator");
  if (typingIndicator) {
    typingIndicator.remove();
  }
}

// Add enter key support
document.getElementById("user-input").addEventListener("keypress", function(event) {
  if (event.key === "Enter") {
    sendQuery();
  }
});

// Add empty state on load
document.addEventListener("DOMContentLoaded", function() {
  const chatBox = document.getElementById("chat-box");
  const emptyState = document.createElement("div");
  emptyState.className = "empty-state";
  emptyState.innerHTML = `
    <div class="empty-state-icon">🎓</div>
    <div class="empty-state-text">Welcome to University Assistant</div>
    <div class="empty-state-subtext">Ask me about documents, courses, or general university information</div>
  `;
  chatBox.appendChild(emptyState);
});
