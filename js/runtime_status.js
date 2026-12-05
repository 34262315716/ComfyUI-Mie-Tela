import { app } from "../../scripts/app.js";
import { ComfyWidgets } from "../../scripts/widgets.js";

function partialExecutionId(node) {
    const graph = node.graph;
    const root = graph?.rootGraph ?? app.graph;
    if (!graph || !root || graph === root || graph.isRootGraph) {
        return String(node.id);
    }

    function pathTo(current) {
        for (const parent of current.nodes ?? current._nodes ?? []) {
            const child = parent.subgraph;
            if (!child) {
                continue;
            }
            if (child === graph) {
                return String(parent.id);
            }
            const suffix = pathTo(child);
            if (suffix !== undefined) {
                return `${parent.id}:${suffix}`;
            }
        }
    }

    const prefix = pathTo(root);
    if (prefix === undefined) {
        throw new Error("Could not locate the Tela check inside its subgraph.");
    }
    return `${prefix}:${node.id}`;
}

function showStatus(node, text) {
    if (!node.telaStatusWidget) {
        const { widget } = ComfyWidgets.STRING(node, "Runtime status", ["STRING", { multiline: true }], app);
        widget.inputEl.readOnly = true;
        widget.inputEl.setAttribute("aria-label", "Tela runtime status");
        widget.serialize = false;
        widget.options.serialize = false;
        node.telaStatusWidget = widget;
        node.setSize([Math.max(400, node.size[0]), Math.max(205, node.size[1])]);
    }

    node.telaStatusWidget.value = text;
    node.setDirtyCanvas(true, true);
}

app.registerExtension({
    name: "Mie.TelaCheckRuntime",
    beforeRegisterNodeDef(nodeType, nodeData) {
        if (nodeData.name !== "MieTelaCheckRuntime") {
            return;
        }

        const onNodeCreated = nodeType.prototype.onNodeCreated;
        nodeType.prototype.onNodeCreated = function () {
            const result = onNodeCreated?.apply(this, arguments);
            const button = this.addWidget("button", "Check Runtime", null, async () => {
                showStatus(this, "Checking the Tela runtime and local backup ZIP…");
                try {
                    await app.queuePrompt(0, 1, [partialExecutionId(this)]);
                } catch (error) {
                    showStatus(this, `Could not queue the Tela runtime check. ${error.message ?? error}`);
                }
            }, { serialize: false });
            button.serialize = false;
            return result;
        };

        const onExecuted = nodeType.prototype.onExecuted;
        nodeType.prototype.onExecuted = function (output) {
            onExecuted?.apply(this, arguments);
            if (!Array.isArray(output?.text)) {
                return;
            }

            showStatus(this, output.text.join("\n"));
        };
    },
});
