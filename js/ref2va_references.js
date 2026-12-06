import { app } from "../../scripts/app.js";

const NODE_ID = "MieTelaRef2VASampler";
const PICTURE_SOCKET = /^reference_images[.]ref_image_(\d+)$/;

const MEDIA_LABELS = {
    reference_video: { empty: "Add Reference Video", connected: "Video 1" },
    reference_audio: { empty: "Add Reference Audio", connected: "Audio 1" },
};

function presentReferences(node) {
    const pictureSlots = [];
    for (const input of node.inputs ?? []) {
        if (input.name === "reference_images" && input.type === "COMFY_AUTOGROW_V3") {
            // ComfyUI keeps this group internally to manage the real IMAGE inputs.
            input.hidden = true;
            continue;
        }
        const picture = PICTURE_SOCKET.exec(input.name);
        if (picture) {
            pictureSlots.push({ input, index: Number(picture[1]) });
            continue;
        }
        const labels = MEDIA_LABELS[input.name];
        if (labels) {
            input.label = input.link == null ? labels.empty : labels.connected;
        }
    }
    pictureSlots.sort((a, b) => a.index - b.index);
    let connectedIndex = 0;
    for (const { input } of pictureSlots) {
        input.label = input.link == null ? "Add Reference Picture" : "Picture " + (++connectedIndex);
    }
    node.setDirtyCanvas?.(true, true);
}

app.registerExtension({
    name: "Mie.TelaRef2VAReferences",
    beforeRegisterNodeDef(nodeType, nodeData) {
        if (nodeData.name !== NODE_ID) return;
        for (const hook of ["onNodeCreated", "onConfigure", "onConnectionsChange"]) {
            const original = nodeType.prototype[hook];
            nodeType.prototype[hook] = function (...args) {
                const result = original?.apply(this, args);
                queueMicrotask(() => presentReferences(this));
                return result;
            };
        }
    },
});
