.pragma library

// The app's own texts. The brewing screens come from BurPi itself, in all of its languages.
var STRINGS = {
    nb: {
        connect_intro: "Telefonen må være på samme nettverk som BurPi.",
        searching: "Ser etter BurPi på dette nettverket…",
        found_none: "Fant ingen BurPi. Sjekk at den er slått på og at telefonen er på samme WiFi, eller skriv inn adressen under.",
        found_some: "Trykk på BurPi-en du vil bruke.",
        search_again: "Søk på nytt",
        manual_title: "Eller skriv inn adressen",
        manual_label: "Adresse, for eksempel 192.168.1.50",
        manual_help: "Adressen står på BurPi-skjermen under Innstillinger › Nettverk. Port 8080 brukes hvis du ikke skriver en annen (192.168.1.50:8081).",
        connect: "Koble til",
        connecting: "Kobler til %1…",
        bad_address: "Det ser ikke ut som en adresse. Skriv for eksempel 192.168.1.50.",
        not_local: "BurPi kan bare brukes på det lokale nettverket.",
        no_answer: "Ingen BurPi svarte på %1.",
        last_used: "Sist brukt",
        error_title: "Får ikke kontakt med BurPi",
        error_text: "%1 svarer ikke. Sjekk at BurPi er på og at telefonen er på samme nettverk.",
        retry: "Prøv igjen",
        choose_other: "Velg en annen BurPi",
        downloaded: "Lastet ned",
        download_failed: "Nedlastingen mislyktes",
        ready: "Klar"
    },
    en: {
        connect_intro: "The phone must be on the same network as BurPi.",
        searching: "Looking for BurPi on this network…",
        found_none: "No BurPi found. Check that it is switched on and that the phone is on the same WiFi, or type the address below.",
        found_some: "Tap the BurPi you want to use.",
        search_again: "Search again",
        manual_title: "Or type the address",
        manual_label: "Address, for example 192.168.1.50",
        manual_help: "The address is shown on BurPi's screen under Settings › Network. Port 8080 is used unless you type another one (192.168.1.50:8081).",
        connect: "Connect",
        connecting: "Connecting to %1…",
        bad_address: "That doesn't look like an address. Type for example 192.168.1.50.",
        not_local: "BurPi can only be used on the local network.",
        no_answer: "No BurPi answered at %1.",
        last_used: "Last used",
        error_title: "Can't reach BurPi",
        error_text: "%1 doesn't answer. Check that BurPi is on and that the phone is on the same network.",
        retry: "Try again",
        choose_other: "Choose another BurPi",
        downloaded: "Downloaded",
        download_failed: "The download failed",
        ready: "Ready"
    }
}

function t(key, value) {
    var norwegian = /^(nb|nn|no)/.test(Qt.locale().name)
    var s = STRINGS[norwegian ? "nb" : "en"][key]
    return value === undefined ? s : s.replace("%1", value)
}
