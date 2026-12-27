<#--
  Keycloak 26.8.3'ün keycloak.v2 temasından kopyaladığım tek şablon. Tek farkı, "Diğer cihazlardan
  çıkış yap" kutusunun işaretli gelmesi (value=true). Parolasını çaldırdığı için sıfırlayan kişi
  kutuyu fark etmezse hırsızın oturumu açık kalırdı. Kullanıcı isterse işareti kaldırabilir.
-->
<#import "field.ftl" as field>
<#macro logoutOtherSessions>
    <div id="kc-form-options" class="${properties.kcFormOptionsClass!}">
        <div class="${properties.kcFormOptionsWrapperClass!}">
            <@field.checkbox name="logout-sessions" label=msg("logoutOtherSessions") value=true />
        </div>
    </div>
</#macro>
