const peer = new RTCPeerConnection({ iceServers: [{ urls: "stun:127.0.0.1:9912" }] });
peer.createDataChannel("probe");
