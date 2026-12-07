(function () {
  const mapas = [];

  function initializeMap(wrapper) {
    const form = wrapper.closest('form');
    const campo = nome => form.elements.namedItem(nome);
    const latitude = campo('latitude');
    const longitude = campo('longitude');
    const cep = campo('cep');
    const confirmacao = campo('confirmar_localizacao');
    const fotos = campo('fotos');
    const categoria = campo('categoria');
    const descricao = campo('descricao');
    const status = wrapper.querySelector('.js-location-status');
    const fotoStatus = form.querySelector('.js-photo-status') || status;
    const modal = wrapper.querySelector('.js-location-modal');
    const busca = wrapper.querySelector('.js-map-search');
    let versaoLocal = 0;
    let versaoFoto = 0;
    let marcador;
    let mapa;

    function fecharModal() {
      modal?.classList.add('is-hidden');
      mapa?.invalidateSize();
    }

    function desenhar(lat, lng, zoom) {
      if (!mapa) return;
      if (!marcador) {
        marcador = L.marker([lat, lng], {draggable: true}).addTo(mapa);
        marcador.on('dragend', () => {
          const ponto = marcador.getLatLng();
          selecionar(ponto.lat, ponto.lng, null, true);
        });
      } else {
        marcador.setLatLng([lat, lng]);
      }
      if (zoom) mapa.setView([lat, lng], zoom);
    }

    async function preencherCep(lat, lng, versao) {
      const anterior = cep.value;
      const url = new URL('https://nominatim.openstreetmap.org/reverse');
      url.search = new URLSearchParams({format: 'json', addressdetails: '1', lat, lon: lng});
      try {
        const resposta = await fetch(url);
        if (!resposta.ok) throw new Error();
        const {address} = await resposta.json();
        const digitos = (address?.postcode || '').replace(/\D/g, '');
        if (versao === versaoLocal && cep.value === anterior) {
          cep.value = digitos.length === 8 ? digitos.replace(/^(.....)/, '$1-') : '';
          if (!cep.value) status.textContent = 'CEP não identificado. Informe o CEP manualmente.';
        }
      } catch {
        if (versao === versaoLocal) status.textContent = 'Busca de CEP indisponível. Você pode digitar o CEP.';
      }
    }

    function selecionar(lat, lng, zoom, buscarCep = true) {
      if (!Number.isFinite(lat) || !Number.isFinite(lng) || Math.abs(lat) > 90 || Math.abs(lng) > 180) return;
      const versao = ++versaoLocal;
      latitude.value = lat.toFixed(6);
      longitude.value = lng.toFixed(6);
      confirmacao.checked = false;
      fecharModal();
      desenhar(lat, lng, zoom);
      status.textContent = 'Revise e confirme as coordenadas da ocorrência.';
      if (buscarCep) {
        cep.value = '';
        preencherCep(lat, lng, versao);
      }
    }

    function coordenadasDigitadas() {
      if (latitude.value && longitude.value && latitude.validity.valid && longitude.validity.valid) {
        fecharModal();
        desenhar(Number(latitude.value), Number(longitude.value), 16);
      }
    }

    if (window.L) {
      mapa = L.map(wrapper.querySelector('.js-sinus-map')).setView([
        Number(wrapper.dataset.defaultLat), Number(wrapper.dataset.defaultLng)
      ], 14);
      L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
        attribution: '© OpenStreetMap', maxZoom: 19
      }).addTo(mapa);
      mapa.on('click', event => selecionar(event.latlng.lat, event.latlng.lng, null, true));
      mapas.push(mapa);
      coordenadasDigitadas();
    } else {
      fecharModal();
    }

    for (const entrada of [latitude, longitude]) {
      entrada.addEventListener('input', () => {
        versaoLocal++;
        confirmacao.checked = false;
      });
      entrada.addEventListener('change', () => {
        if (latitude.value && longitude.value && latitude.validity.valid && longitude.validity.valid) {
          selecionar(Number(latitude.value), Number(longitude.value), 16);
        }
      });
    }

    async function analisarFoto(sugerir) {
      const versao = ++versaoFoto;
      const foto = fotos.files[0];
      if (!foto) {
        fotoStatus.textContent = '';
        return;
      }

      const localInicial = versaoLocal;
      const dados = new FormData();
      dados.append('foto', foto);
      dados.append('sugerir', sugerir ? '1' : '0');
      fotoStatus.textContent = 'Analisando fotografia e gerando sugestões…';

      try {
        const resposta = await fetch(wrapper.dataset.preenchimentoUrl, {
          method: 'POST',
          credentials: 'same-origin',
          headers: {'X-CSRFToken': campo('csrfmiddlewaretoken').value},
          body: dados
        });
        const resultado = await resposta.json();
        if (versao !== versaoFoto) return;
        if (!resposta.ok) {
          fotoStatus.textContent = resultado.erro || 'Foto indisponível para análise.';
          return;
        }
        if (resultado.categoria && !categoria.value) categoria.value = resultado.categoria;
        if (resultado.descricao && !descricao.value) descricao.value = resultado.descricao;
        if (resultado.latitude != null && resultado.longitude != null &&
            localInicial === versaoLocal && !latitude.value && !longitude.value) {
          selecionar(Number(resultado.latitude), Number(resultado.longitude), 17, true);
        } else if (!latitude.value || !longitude.value) {
          status.textContent = 'Informe o local pelo GPS, pelo mapa ou pelas coordenadas.';
        }
        if (resultado.aviso) fotoStatus.textContent = resultado.aviso;
        else fotoStatus.textContent = 'Análise concluída. Revise os campos e a localização.';
      } catch {
        if (versao === versaoFoto) fotoStatus.textContent = 'Análise indisponível. Preencha os campos manualmente.';
      }
    }

    function usarGps() {
      fecharModal();
      if (!navigator.geolocation) {
        status.textContent = 'GPS indisponível. Marque no mapa ou digite as coordenadas.';
        return;
      }
      const versao = ++versaoLocal;
      status.textContent = 'Obtendo localização atual…';
      navigator.geolocation.getCurrentPosition(
        ({coords}) => {
          if (versao === versaoLocal) selecionar(coords.latitude, coords.longitude, 17, true);
        },
        () => {
          if (versao === versaoLocal) status.textContent = 'GPS indisponível ou recusado. Informe o local manualmente.';
        },
        {enableHighAccuracy: true, timeout: 10000, maximumAge: 0}
      );
    }

    async function buscarEndereco() {
      const endereco = busca.value.trim();
      if (!endereco) return;
      const versao = ++versaoLocal;
      const url = new URL('https://nominatim.openstreetmap.org/search');
      url.search = new URLSearchParams({format: 'json', limit: '1', countrycodes: 'br', q: endereco});
      try {
        const resposta = await fetch(url);
        if (!resposta.ok) throw new Error();
        const [ponto] = await resposta.json();
        if (versao !== versaoLocal) return;
        if (ponto) selecionar(Number(ponto.lat), Number(ponto.lon), 17, true);
        else status.textContent = 'Endereço não encontrado. Informe o local manualmente.';
      } catch {
        if (versao === versaoLocal) status.textContent = 'Busca indisponível. Informe o local manualmente.';
      }
    }

    fotos.addEventListener('change', () => analisarFoto(true));
    const estrategiasLocalizacao = {gps: usarGps, manual: fecharModal, endereco: buscarEndereco};
    wrapper.querySelectorAll('[data-localizacao]').forEach(botao => {
      botao.addEventListener('click', estrategiasLocalizacao[botao.dataset.localizacao]);
    });
    busca.addEventListener('keydown', evento => {
      if (evento.key === 'Enter') {
        evento.preventDefault();
        buscarEndereco();
      }
    });
  }

  document.addEventListener('DOMContentLoaded', () => {
    document.querySelectorAll('[data-sinus-map]').forEach(initializeMap);
  });
  window.SINUS_MAPS = {invalidateAll: () => mapas.forEach(mapa => mapa.invalidateSize())};
})();
