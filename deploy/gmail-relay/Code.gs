/**
 * Relais d'envoi de la van app (alvea.agent@gmail.com).
 *
 * Railway bloque le SMTP sortant (ports 465/587) sur l'offre Hobby. Le serveur construit le mail complet
 * (Message-ID, In-Reply-To, PDF joint) et le POSTe ici en HTTPS ; ce script l'envoie par l'API Gmail du compte
 * qui l'a déployé et renvoie le Message-ID réellement envoyé (le van s'en sert pour rattacher les réponses du client).
 *
 * Installation (connecté à alvea.agent@gmail.com) : voir deploy/gmail-relay/README.md.
 */

function doPost(e) {
  try {
    var req = JSON.parse(e.postData.contents);
    var token = PropertiesService.getScriptProperties().getProperty('RELAY_TOKEN');
    if (!token || req.token !== token) return out_({ok: false, error: 'jeton refusé'});
    if (!req.raw) return out_({ok: false, error: 'mail vide'});
    var sent = Gmail.Users.Messages.send({raw: req.raw}, 'me');
    var meta = Gmail.Users.Messages.get('me', sent.id, {format: 'metadata', metadataHeaders: ['Message-ID']});
    var mid = (meta.payload.headers || []).filter(function (h) { return h.name.toLowerCase() === 'message-id'; })[0];
    return out_({ok: true, id: sent.id, message_id: mid ? mid.value : null});
  } catch (err) {
    return out_({ok: false, error: String(err)});
  }
}

/** GET : vérifie que le déploiement répond (n'envoie rien). */
function doGet() {
  return out_({ok: true, relay: 'van-app', configured: !!PropertiesService.getScriptProperties().getProperty('RELAY_TOKEN')});
}

/** À lancer une fois depuis l'éditeur : crée le jeton partagé et l'affiche dans le journal d'exécution. */
function setup() {
  var t = Utilities.getUuid().replace(/-/g, '') + Utilities.getUuid().replace(/-/g, '');
  PropertiesService.getScriptProperties().setProperty('RELAY_TOKEN', t);
  Logger.log('RELAY_TOKEN (à copier dans DESK_SEND_TOKEN sur Railway) : ' + t);
}

function out_(o) {
  return ContentService.createTextOutput(JSON.stringify(o)).setMimeType(ContentService.MimeType.JSON);
}
