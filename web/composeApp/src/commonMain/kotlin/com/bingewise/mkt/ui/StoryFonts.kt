package com.bingewise.mkt.ui

import androidx.compose.runtime.Composable
import androidx.compose.ui.text.font.Font
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import marketing_studio.composeapp.generated.resources.Res
import marketing_studio.composeapp.generated.resources.bebas_neue_regular
import marketing_studio.composeapp.generated.resources.ibm_plex_mono_bold
import marketing_studio.composeapp.generated.resources.ibm_plex_mono_regular
import marketing_studio.composeapp.generated.resources.lora_regular
import marketing_studio.composeapp.generated.resources.montserrat_extrabold
import marketing_studio.composeapp.generated.resources.montserrat_regular
import org.jetbrains.compose.resources.Font

object StoryFonts {

    @Composable
    fun headline(): FontFamily = FontFamily(
        Font(resource = Res.font.bebas_neue_regular, weight = FontWeight.Normal)
    )

    @Composable
    fun label(): FontFamily = FontFamily(
        Font(resource = Res.font.montserrat_extrabold, weight = FontWeight.ExtraBold)
    )

    @Composable
    fun body(): FontFamily = FontFamily(
        Font(resource = Res.font.lora_regular, weight = FontWeight.Normal)
    )

    @Composable
    fun mono(): FontFamily = FontFamily(
        Font(resource = Res.font.ibm_plex_mono_regular, weight = FontWeight.Normal)
    )

    @Composable
    fun monoBold(): FontFamily = FontFamily(
        Font(resource = Res.font.ibm_plex_mono_bold, weight = FontWeight.Bold)
    )
}
