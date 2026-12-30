// Hands the read on to the page. It is a part of its own, so only the read is sent each second.
export default function ({ data }) {
  window.deskRead = data;
  window.dispatchEvent(new CustomEvent('desk-read'));
}
