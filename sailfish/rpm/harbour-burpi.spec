Name:       harbour-burpi
Summary:    Brew with your BurPi brewery controller
# Placeholder: build.sh fills in the version from burpi/__init__.py.
Version:    0.0.0
Release:    1
License:    MIT
URL:        https://github.com/demo081286/burpi
Source0:    %{name}-%{version}.tar.bz2
Requires:   sailfishsilica-qt5 >= 0.10.9
Requires:   sailfish-components-webview-qt5
Requires:   sailfish-components-webview-qt5-popups
Requires:   sailfish-components-webview-qt5-pickers
Requires:   nemo-qml-plugin-configuration-qt5
Requires:   nemo-qml-plugin-notifications-qt5
Requires:   libkeepalive
BuildRequires:  pkgconfig(sailfishapp) >= 1.0.2
BuildRequires:  pkgconfig(Qt5Core)
BuildRequires:  pkgconfig(Qt5Qml)
BuildRequires:  pkgconfig(Qt5Quick)
BuildRequires:  pkgconfig(Qt5Network)
BuildRequires:  desktop-file-utils

%description
BurPi is an open source brewery controller for the Raspberry Pi. This app finds BurPi on your
WiFi, shows its screens on your phone, and tells you when it's time to add hops, when a step
needs you, or when a safety fault locks the heaters.

%prep
%setup -q -n %{name}-%{version}

%build
%qmake5 BURPI_VERSION=%{version}
%make_build

%install
%qmake5_install
%{__strip} %{buildroot}%{_bindir}/%{name}
desktop-file-install --delete-original --dir %{buildroot}%{_datadir}/applications \
    %{buildroot}%{_datadir}/applications/*.desktop

%files
%defattr(-,root,root,-)
%{_bindir}/%{name}
%{_datadir}/%{name}
%{_datadir}/applications/%{name}.desktop
%{_datadir}/icons/hicolor/*/apps/%{name}.png
