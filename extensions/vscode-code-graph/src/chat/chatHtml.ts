import type * as vscode from "vscode";

export function getChatHtml(_webview: vscode.Webview): string {
  return /*html*/ `<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <style>
    * { box-sizing: border-box; margin: 0; padding: 0; }
    body {
      font-family: var(--vscode-font-family);
      font-size: var(--vscode-font-size);
      color: var(--vscode-foreground);
      background: var(--vscode-sideBar-background);
      display: flex;
      flex-direction: column;
      height: 100vh;
    }
    #messages {
      flex: 1;
      overflow-y: auto;
      padding: 8px;
    }
    .msg {
      margin-bottom: 12px;
      padding: 8px 10px;
      border-radius: 6px;
      line-height: 1.5;
      white-space: pre-wrap;
      word-break: break-word;
    }
    .msg.user {
      background: var(--vscode-input-background);
      border: 1px solid var(--vscode-input-border, transparent);
    }
    .msg.assistant {
      background: var(--vscode-editor-background);
      border: 1px solid var(--vscode-panel-border, transparent);
    }
    .msg-label {
      font-size: 11px;
      font-weight: 600;
      text-transform: uppercase;
      margin-bottom: 4px;
      color: var(--vscode-descriptionForeground);
    }
    .feedback-row {
      display: flex;
      gap: 6px;
      margin-top: 6px;
    }
    .feedback-btn {
      background: transparent;
      border: 1px solid var(--vscode-button-secondaryBackground, #555);
      color: var(--vscode-foreground);
      padding: 2px 8px;
      border-radius: 4px;
      cursor: pointer;
      font-size: 13px;
    }
    .feedback-btn:hover {
      background: var(--vscode-button-secondaryHoverBackground, #444);
    }
    .feedback-btn.selected {
      background: var(--vscode-button-background);
      color: var(--vscode-button-foreground);
    }
    #context-chips {
      display: flex;
      flex-wrap: wrap;
      gap: 4px;
      padding: 4px 8px;
    }
    .chip {
      display: inline-flex;
      align-items: center;
      gap: 4px;
      padding: 2px 8px;
      border-radius: 12px;
      font-size: 11px;
      background: var(--vscode-badge-background);
      color: var(--vscode-badge-foreground);
      cursor: pointer;
    }
    .chip:hover { opacity: 0.8; }
    #loading {
      display: none;
      padding: 8px;
      color: var(--vscode-descriptionForeground);
      font-style: italic;
    }
    #error-bar {
      display: none;
      padding: 8px;
      background: var(--vscode-inputValidation-errorBackground, #5a1d1d);
      color: var(--vscode-errorForeground);
      border-radius: 4px;
      margin: 4px 8px;
    }
    #input-area {
      display: flex;
      gap: 4px;
      padding: 8px;
      border-top: 1px solid var(--vscode-panel-border, #333);
    }
    #input-area textarea {
      flex: 1;
      resize: none;
      background: var(--vscode-input-background);
      color: var(--vscode-input-foreground);
      border: 1px solid var(--vscode-input-border, transparent);
      border-radius: 4px;
      padding: 6px 8px;
      font-family: inherit;
      font-size: inherit;
      min-height: 36px;
      max-height: 120px;
    }
    #input-area textarea:focus { outline: 1px solid var(--vscode-focusBorder); }
    #send-btn {
      background: var(--vscode-button-background);
      color: var(--vscode-button-foreground);
      border: none;
      border-radius: 4px;
      padding: 6px 12px;
      cursor: pointer;
      font-weight: 600;
    }
    #send-btn:hover { background: var(--vscode-button-hoverBackground); }
    details.context-detail {
      margin-top: 4px;
      font-size: 12px;
    }
    details.context-detail summary {
      cursor: pointer;
      color: var(--vscode-descriptionForeground);
    }
  </style>
</head>
<body>
  <div id="messages"></div>
  <div id="context-chips"></div>
  <div id="loading"></div>
  <div id="error-bar"></div>
  <div id="input-area">
    <textarea id="user-input" placeholder="Ask about your code..." rows="1"></textarea>
    <button id="send-btn">Send</button>
  </div>

  <script>
    const vscode = acquireVsCodeApi();
    const messagesEl = document.getElementById('messages');
    const chipsEl = document.getElementById('context-chips');
    const loadingEl = document.getElementById('loading');
    const errorEl = document.getElementById('error-bar');
    const inputEl = document.getElementById('user-input');
    const sendBtn = document.getElementById('send-btn');

    sendBtn.addEventListener('click', sendMessage);
    inputEl.addEventListener('keydown', (e) => {
      if (e.key === 'Enter' && !e.shiftKey) {
        e.preventDefault();
        sendMessage();
      }
    });

    function sendMessage() {
      const text = inputEl.value.trim();
      if (!text) return;
      inputEl.value = '';
      errorEl.style.display = 'none';
      vscode.postMessage({ type: 'userMessage', text });
    }

    window.addEventListener('message', (event) => {
      const msg = event.data;
      switch (msg.type) {
        case 'addMessage':
          addMessage(msg.role, msg.text, msg.requestId);
          break;
        case 'showLoading':
          loadingEl.textContent = msg.text;
          loadingEl.style.display = 'block';
          break;
        case 'showError':
          loadingEl.style.display = 'none';
          errorEl.textContent = msg.text;
          errorEl.style.display = 'block';
          break;
        case 'showContextChips':
          showChips(msg.nodes);
          break;
        case 'feedbackAck':
          break;
      }
    });

    function addMessage(role, text, requestId) {
      loadingEl.style.display = 'none';
      const div = document.createElement('div');
      div.className = 'msg ' + role;

      const label = document.createElement('div');
      label.className = 'msg-label';
      label.textContent = role === 'user' ? 'You' : 'Assistant';
      div.appendChild(label);

      const body = document.createElement('div');
      body.textContent = text;
      div.appendChild(body);

      if (role === 'assistant' && requestId) {
        const row = document.createElement('div');
        row.className = 'feedback-row';
        const up = document.createElement('button');
        up.className = 'feedback-btn';
        up.textContent = '\\u{1F44D}';
        up.onclick = () => { sendFeedback(requestId, 1, up, down); };
        const down = document.createElement('button');
        down.className = 'feedback-btn';
        down.textContent = '\\u{1F44E}';
        down.onclick = () => { sendFeedback(requestId, -1, down, up); };
        row.appendChild(up);
        row.appendChild(down);
        div.appendChild(row);
      }

      messagesEl.appendChild(div);
      messagesEl.scrollTop = messagesEl.scrollHeight;
    }

    function sendFeedback(requestId, rating, selected, other) {
      selected.classList.add('selected');
      other.classList.remove('selected');
      vscode.postMessage({ type: 'feedback', requestId, rating });
    }

    function showChips(nodes) {
      chipsEl.innerHTML = '';
      for (const n of nodes) {
        const chip = document.createElement('span');
        chip.className = 'chip';
        chip.textContent = n.kind + ': ' + n.name;
        chip.title = n.filePath + ':' + n.startLine;
        chip.onclick = () => {
          vscode.postMessage({ type: 'openFile', filePath: n.filePath, line: n.startLine });
        };
        chipsEl.appendChild(chip);
      }
    }
  </script>
</body>
</html>`;
}
