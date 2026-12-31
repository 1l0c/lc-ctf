// English messages. The source of truth is i18n/messages/en.json (checked by the i18n lint rules);
// Vuetify's own component strings are merged in under `$vuetify`.
import { en as vuetifyEn } from 'vuetify/locale'
import messages from '../messages/en.json'

export default { ...messages, $vuetify: vuetifyEn }
