# VPN corporativa (exemplo — substitua pelos documentos reais da empresa)

A empresa usa o cliente de VPN "FortiClient". O endereço do servidor é vpn.empresa-exemplo.com.br, porta 443.

## Erro "Credenciais inválidas" ao conectar na VPN

1. Confirme que está usando o mesmo usuário e senha do e-mail corporativo (sem o @empresa).
2. Se a senha foi trocada há pouco, aguarde 15 minutos para a sincronização.
3. Se a conta estiver bloqueada após 5 tentativas, ela é liberada automaticamente em 30 minutos, ou abra um chamado para liberação imediata.

## VPN conecta, mas sistemas internos não abrem

1. Desconecte e conecte novamente a VPN.
2. No Windows, abra o Prompt de Comando e execute: ipconfig /flushdns
3. Teste abrir http://intranet.empresa-exemplo.com.br. Se não abrir, abra um chamado informando o resultado.

## VPN cai a cada poucos minutos

Geralmente é instabilidade da internet de casa. Teste por cabo em vez de Wi-Fi. Se persistir, abra chamado com prioridade média.
