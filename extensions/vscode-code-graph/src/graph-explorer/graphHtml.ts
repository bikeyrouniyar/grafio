import type * as vscode from "vscode";

export function getGraphHtml(_webview: vscode.Webview): string {
  return /*html*/ `<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <script src="https://cdnjs.cloudflare.com/ajax/libs/vis-network/9.1.6/dist/vis-network.min.js"></script>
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
    #search-bar {
      display: flex;
      gap: 4px;
      padding: 6px 8px;
      border-bottom: 1px solid var(--vscode-panel-border, #333);
    }
    #search-bar input {
      flex: 1;
      background: var(--vscode-input-background);
      color: var(--vscode-input-foreground);
      border: 1px solid var(--vscode-input-border, transparent);
      border-radius: 4px;
      padding: 4px 8px;
      font-family: inherit;
      font-size: inherit;
    }
    #search-bar input:focus { outline: 1px solid var(--vscode-focusBorder); }
    #graph-container {
      flex: 1;
      min-height: 300px;
    }
    #node-detail {
      display: none;
      padding: 8px;
      border-top: 1px solid var(--vscode-panel-border, #333);
      max-height: 180px;
      overflow-y: auto;
    }
    #node-detail h3 {
      font-size: 13px;
      margin-bottom: 4px;
    }
    #node-detail .detail-row {
      font-size: 12px;
      margin-bottom: 2px;
      color: var(--vscode-descriptionForeground);
    }
    #node-detail .actions {
      display: flex;
      gap: 6px;
      margin-top: 6px;
    }
    .action-btn {
      background: var(--vscode-button-secondaryBackground, #333);
      color: var(--vscode-button-secondaryForeground, #ccc);
      border: none;
      border-radius: 4px;
      padding: 3px 10px;
      cursor: pointer;
      font-size: 12px;
    }
    .action-btn:hover {
      background: var(--vscode-button-secondaryHoverBackground, #444);
    }
    #empty-state {
      display: flex;
      align-items: center;
      justify-content: center;
      flex: 1;
      color: var(--vscode-descriptionForeground);
      font-style: italic;
      padding: 20px;
      text-align: center;
    }
  </style>
</head>
<body>
  <div id="search-bar">
    <input type="text" id="search-input" placeholder="Search symbols..." />
  </div>
  <div id="graph-container"></div>
  <div id="empty-state">Open a file or search to explore the code graph.</div>
  <div id="node-detail">
    <h3 id="detail-name"></h3>
    <div class="detail-row" id="detail-kind"></div>
    <div class="detail-row" id="detail-file"></div>
    <div class="detail-row" id="detail-fqname"></div>
    <div class="actions">
      <button class="action-btn" id="btn-open">Open File</button>
      <button class="action-btn" id="btn-expand">Expand</button>
      <button class="action-btn" id="btn-ask">Ask About This</button>
    </div>
  </div>

  <script>
    const vscode = acquireVsCodeApi();
    const graphContainer = document.getElementById('graph-container');
    const emptyState = document.getElementById('empty-state');
    const detailPanel = document.getElementById('node-detail');
    const searchInput = document.getElementById('search-input');

    let network = null;
    let nodesDataSet = null;
    let edgesDataSet = null;
    let nodeMap = {};
    let selectedNode = null;

    const KIND_COLORS = {
      function: '#4FC1FF',
      method: '#4FC1FF',
      class: '#C586C0',
      interface: '#4EC9B0',
      module: '#DCDCAA',
      file: '#8DB9E2',
      variable: '#9CDCFE',
      constant: '#4FC1FF',
      enum: '#B5CEA8',
      type: '#4EC9B0',
      property: '#9CDCFE',
      import: '#CE9178',
      external: '#808080',
    };

    const KIND_SHAPES = {
      class: 'diamond',
      interface: 'triangle',
      module: 'square',
      file: 'square',
    };

    function getColor(kind) { return KIND_COLORS[kind] || '#CCCCCC'; }
    function getShape(kind) { return KIND_SHAPES[kind] || 'dot'; }

    searchInput.addEventListener('keydown', (e) => {
      if (e.key === 'Enter') {
        const q = searchInput.value.trim();
        if (q) vscode.postMessage({ type: 'searchSymbol', query: q });
      }
    });

    document.getElementById('btn-open').addEventListener('click', () => {
      if (selectedNode) {
        vscode.postMessage({
          type: 'openFile',
          filePath: selectedNode.filePath,
          line: selectedNode.startLine,
        });
      }
    });

    document.getElementById('btn-expand').addEventListener('click', () => {
      if (selectedNode) {
        vscode.postMessage({ type: 'expandNode', nodeId: selectedNode.nodeId });
      }
    });

    document.getElementById('btn-ask').addEventListener('click', () => {
      if (selectedNode) {
        vscode.postMessage({
          type: 'openFile',
          filePath: selectedNode.filePath,
          line: selectedNode.startLine,
        });
      }
    });

    const networkOptions = {
      nodes: {
        font: { color: '#CCCCCC', size: 12 },
        borderWidth: 2,
        size: 18,
      },
      edges: {
        font: { color: '#999', size: 10, align: 'middle' },
        arrows: { to: { enabled: true, scaleFactor: 0.8 } },
        color: { color: '#666', highlight: '#AAA' },
        smooth: { type: 'continuous' },
      },
      physics: {
        solver: 'forceAtlas2Based',
        forceAtlas2Based: {
          gravitationalConstant: -40,
          centralGravity: 0.005,
          springLength: 120,
          springConstant: 0.04,
        },
        stabilization: { iterations: 100 },
      },
      interaction: {
        hover: true,
        tooltipDelay: 200,
      },
    };

    window.addEventListener('message', (event) => {
      const msg = event.data;
      switch (msg.type) {
        case 'setGraphData':
          renderGraph(msg.nodes, msg.edges);
          break;
        case 'expandNode':
          addToGraph(msg.nodes, msg.edges);
          break;
        case 'searchEmpty':
          break;
      }
    });

    function renderGraph(nodes, edges) {
      emptyState.style.display = 'none';
      graphContainer.style.display = 'block';
      detailPanel.style.display = 'none';
      nodeMap = {};

      const visNodes = [];
      for (const n of nodes) {
        nodeMap[n.nodeId] = n;
        visNodes.push({
          id: n.nodeId,
          label: n.name,
          title: n.kind + ': ' + n.fqName + '\\n' + n.filePath + ':' + n.startLine,
          color: { background: getColor(n.kind), border: getColor(n.kind) },
          shape: getShape(n.kind),
        });
      }

      const visEdges = edges.map((e, i) => ({
        id: 'e' + i,
        from: e.from,
        to: e.to,
        label: e.kind,
        arrows: 'to',
      }));

      nodesDataSet = new vis.DataSet(visNodes);
      edgesDataSet = new vis.DataSet(visEdges);

      if (network) network.destroy();
      network = new vis.Network(
        graphContainer,
        { nodes: nodesDataSet, edges: edgesDataSet },
        networkOptions
      );
      network.on('click', handleClick);
    }

    function addToGraph(nodes, edges) {
      if (!nodesDataSet || !edgesDataSet) return;

      for (const n of nodes) {
        if (!nodeMap[n.nodeId]) {
          nodeMap[n.nodeId] = n;
          nodesDataSet.add({
            id: n.nodeId,
            label: n.name,
            title: n.kind + ': ' + n.fqName + '\\n' + n.filePath + ':' + n.startLine,
            color: { background: getColor(n.kind), border: getColor(n.kind) },
            shape: getShape(n.kind),
          });
        }
      }

      const existingEdgeIds = new Set(edgesDataSet.getIds());
      let idx = existingEdgeIds.size;
      for (const e of edges) {
        const edgeId = 'e' + idx++;
        edgesDataSet.add({
          id: edgeId,
          from: e.from,
          to: e.to,
          label: e.kind,
          arrows: 'to',
        });
      }
    }

    function handleClick(params) {
      if (params.nodes.length > 0) {
        const nodeId = params.nodes[0];
        selectedNode = nodeMap[nodeId];
        if (selectedNode) {
          document.getElementById('detail-name').textContent = selectedNode.name;
          document.getElementById('detail-kind').textContent = 'Kind: ' + selectedNode.kind;
          document.getElementById('detail-file').textContent = selectedNode.filePath + ':' + selectedNode.startLine;
          document.getElementById('detail-fqname').textContent = selectedNode.fqName;
          detailPanel.style.display = 'block';
        }
      } else {
        detailPanel.style.display = 'none';
        selectedNode = null;
      }
    }

    // Notify extension we're ready
    vscode.postMessage({ type: 'ready' });
  </script>
</body>
</html>`;
}
